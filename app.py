import os
import json
import hashlib
import webbrowser
import threading
import time
from pathlib import Path
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify, send_from_directory
import importlib.util
from datetime import datetime
app = Flask(__name__, template_folder='Frontend', static_folder='Results', static_url_path='/Results')

system_prompt = None
ready_to_chat = False
setup_complete = False
setup_progress = "Initializing..."
setup_errors = None

BACKEND_DIR = Path("Backend")
FINE_TUNING_DIR = Path("Fine_Tuning")
RESULTS_DIR = Path("Results")
FRONTEND_DIR = Path("Frontend")
CREDENTIALS_DIR = Path("Database_Credentials")
CONFIG_FILE = Path("Database_Credentials/db_config.json")

for directory in [BACKEND_DIR, FINE_TUNING_DIR, RESULTS_DIR, FRONTEND_DIR]:
    directory.mkdir(exist_ok=True)

def load_environment():
    load_dotenv(dotenv_path=CREDENTIALS_DIR / ".env", override=True)
    mongodb_url = os.getenv("MONGODB_DATABASE_URL")
    database_name = os.getenv("DATABASE_NAME")
    if not mongodb_url or not database_name:
        global setup_errors
        setup_errors = "MongoDB connection details not found in .env file."
        return None, None
    return mongodb_url, database_name

def hash_connection_details(url, name):
    combined = f"{url}:{name}"
    return hashlib.md5(combined.encode()).hexdigest()

def save_config(url, name, hash_value):
    config = {
        "url": url,
        "name": name,
        "hash": hash_value,
        "timestamp": datetime.now().isoformat()
    }
    with open(CONFIG_FILE, 'w') as f:
        json.dump(config, f)

def load_config():
    if not CONFIG_FILE.exists():
        return None
    try:
        with open(CONFIG_FILE, 'r') as f:
            return json.load(f)
    except Exception as e:
        print(f"Warning: Error reading config file: {e}")
        return None

def check_database_changed(url, name):
    current_hash = hash_connection_details(url, name)
    config = load_config()
    if config is None:
        return True, current_hash
    previous_hash = config.get("hash")
    if previous_hash != current_hash:
        return True, current_hash
    return False, current_hash

def import_module_from_file(module_name, file_path):
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def generate_system_prompt(url, name):
    global setup_progress
    try:
        setup_progress = "Generating system prompt..."
        generate_prompt = import_module_from_file("generate_prompt", BACKEND_DIR / "generate_prompt.py")
        output_file = FINE_TUNING_DIR / "System_Prompt.txt"
        generate_prompt.extract_metadata(url, name, output_file)
        return True
    except Exception as e:
        global setup_errors
        setup_errors = f"Error generating system prompt: {e}"
        print(setup_errors)
        return False

def setup_chat_environment():
    global setup_progress, system_prompt, ready_to_chat, setup_complete, setup_errors
    
    try:
        setup_progress = "Loading environment variables..."
        mongodb_url, database_name = load_environment()
        
        if not mongodb_url or not database_name:
            setup_errors = "MongoDB connection details not found in .env file."
            setup_complete = True
            return
        setup_progress = "Checking database configuration..."
        changed, current_hash = check_database_changed(mongodb_url, database_name)
        if changed:
            setup_progress = "Database configuration has changed. Regenerating system prompt..."
            print(setup_progress)
            if generate_system_prompt(mongodb_url, database_name):
                save_config(mongodb_url, database_name, current_hash)
        else:
            setup_progress = "Database configuration unchanged. Using existing system prompt."
            print(setup_progress)
        setup_progress = "Loading system prompt..."
        system_prompt_file = FINE_TUNING_DIR / "System_Prompt.txt"
        if not system_prompt_file.exists():
            setup_errors = "System prompt file not found. Please generate it first."
            setup_complete = True
            return
        
        with open(system_prompt_file, "r", encoding='utf-8', errors='replace') as file:
            system_prompt = file.read()
        setup_progress = "Configuring API..."
        execute_query_module = import_module_from_file("execute_query", BACKEND_DIR / "execute_query.py")
        api_configured = execute_query_module.configure_genai_api()
        
        if not api_configured:
            setup_errors = "Failed to configure Google API."
            setup_complete = True
            return
        setup_progress = "Setup complete. Ready to chat!"
        ready_to_chat = True
        setup_complete = True
        
    except Exception as e:
        setup_errors = f"Error during setup: {str(e)}"
        setup_complete = True

@app.route('/')
def index():
    return render_template('chat.html')

@app.route('/status')
def status():
    return jsonify({
        'ready': ready_to_chat,
        'setup_complete': setup_complete,
        'progress': setup_progress,
        'error': setup_errors
    })

@app.route('/chat', methods=['POST'])
def chat():
    if not ready_to_chat:
        return jsonify({'error': 'System is not ready for chat yet'}), 503
    
    start_time = time.time()
    user_input = request.json.get('message', '')
    try:
        execute_query_module = import_module_from_file("execute_query", BACKEND_DIR / "execute_query.py")
        response = execute_query_module.get_gemini_response(system_prompt, user_input)
        processed_response = execute_query_module.process_response(response)
        print(f'{"="*50}\n"user_input" : "{user_input}"\n"response" : "{response}"\n{"="*50}')
        
        if processed_response["type"] == "query":
            try:
                mongodb_url = os.getenv("MONGODB_DATABASE_URL")
                db_name = os.getenv("DATABASE_NAME")
                estimation_thread = threading.Thread(
                    target=execute_query_module.estimate_query_time,
                    args=(processed_response["content"], mongodb_url, db_name),
                    daemon=True
                )
                estimation_thread.start()
                
                query_result_path = execute_query_module.execute_mongo_query(
                    processed_response["content"], 
                    mongodb_url,
                    db_name
                )
                
                xlsx_path, txt_path = execute_query_module.convert_json_to_xlsx_and_txt(query_result_path)
                json_content = None
                try:
                    with open(query_result_path, 'r', encoding='utf-8', errors='replace') as f:
                        json_content = json.load(f)
                except (json.JSONDecodeError, FileNotFoundError) as e:
                    print(f"Error reading JSON file: {e}")
                    json_content = [{"error": "Could not read query results", "message": str(e)}]
                
                txt_content = ""
                try:
                    if txt_path and os.path.exists(txt_path):
                        with open(txt_path, 'r', encoding='utf-8', errors='replace') as f:
                            txt_content = f.read()
                except Exception as e:
                    print(f"Error reading text file: {e}")
                    txt_content = "Error reading text results"
                
                total_results = len(json_content) if isinstance(json_content, list) else 1
                is_truncated = total_results > 500
                display_results = json_content[:500] if is_truncated and isinstance(json_content, list) else json_content
                
                end_time = time.time()
                response_time = end_time - start_time
                
                return jsonify({
                    'type': 'query_results',
                    'query': processed_response["content"],
                    'results': display_results,
                    'total_results': total_results,
                    'is_truncated': is_truncated,
                    'files': {
                        'json': os.path.basename(query_result_path) if query_result_path else None,
                        'xlsx': os.path.basename(xlsx_path) if xlsx_path else None,
                        'txt': os.path.basename(txt_path) if txt_path else None
                    },
                    'response_time': response_time,
                    'has_errors': any(isinstance(item, dict) and 'error' in item for item in (json_content if isinstance(json_content, list) else [json_content]))
                })
                
            except Exception as query_error:
                print(f"Error processing query: {query_error}")
                end_time = time.time()
                response_time = end_time - start_time
                
                return jsonify({
                    'type': 'query_error',
                    'content': f"Query execution failed: {str(query_error)}",
                    'response_time': response_time
                })
            
        else:
            end_time = time.time()
            response_time = end_time - start_time
            
            return jsonify({
                'type': processed_response["type"],
                'content': processed_response["content"],
                'response_time': response_time
            })
            
    except Exception as e:
        end_time = time.time()
        response_time = end_time - start_time
        
        print(f"Unexpected error in chat route: {e}")
        return jsonify({
            'error': f"An unexpected error occurred: {str(e)}",
            'response_time': response_time
        }), 500

def open_browser():
    webbrowser.open('http://127.0.0.1:5000/')

if __name__ == "__main__":
    setup_thread = threading.Thread(target=setup_chat_environment, daemon=True)
    setup_thread.start()
    browser_thread = threading.Thread(target=open_browser, daemon=True)
    browser_thread.start()

    host = os.getenv("FLASK_HOST", "0.0.0.0")
    port = int(os.getenv("FLASK_PORT", 5000))
    app.run(debug=False, host=host, port=port)