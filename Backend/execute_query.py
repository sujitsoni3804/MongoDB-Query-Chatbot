import os
import json
import threading
import subprocess
import tempfile
import time
import math
from datetime import datetime
from pathlib import Path
import openpyxl
from google import genai
from google.genai import types
import re
BATCH_SIZE = 50000
QUERY_TIMEOUT = 900

def safe_read_file(file_path, encoding='utf-8', chunk_size=8192):
    """Read file in chunks to handle large files efficiently"""
    try:
        content_chunks = []
        with open(file_path, "r", encoding=encoding, errors='replace') as file:
            while True:
                chunk = file.read(chunk_size)
                if not chunk:
                    break
                content_chunks.append(chunk)
        return ''.join(content_chunks)
    except UnicodeDecodeError:
        encodings = ['latin-1', 'cp1252', 'iso-8859-1']
        for enc in encodings:
            try:
                content_chunks = []
                with open(file_path, "r", encoding=enc, errors='replace') as file:
                    while True:
                        chunk = file.read(chunk_size)
                        if not chunk:
                            break
                        content_chunks.append(chunk)
                return ''.join(content_chunks)
            except Exception:
                continue
    except MemoryError:
        print(f"File too large to read into memory: {file_path}")
        return None
    except Exception as e:
        print(f"Error reading file: {e}")
        try:
            with open(file_path, "rb") as file:
                content = file.read()
                return content.decode('utf-8', errors='replace')
        except Exception as final_e:
            print(f"Final fallback failed: {final_e}")
            return None

def safe_write_file(file_path, content, encoding='utf-8'):
    try:
        with open(file_path, "w", encoding=encoding, errors='replace') as f:
            if isinstance(content, (dict, list)):
                json.dump(content, f, indent=2, ensure_ascii=False, default=str)
            else:
                f.write(str(content))
        return True
    except Exception as e:
        print(f"Error writing file: {e}")
        return False

def load_system_prompt():
    try:
        prompt_path = Path("Fine_Tuning/System_Prompt.txt")
        if not prompt_path.exists():
            print("Error: System prompt file not found.")
            return None
        
        system_prompt = safe_read_file(prompt_path)
        return system_prompt
    except Exception as e:
        print(f"Error loading system prompt: {e}")
        return None

def configure_genai_api():
    try:
        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            print("Error: Google API key not found in .env file.")
            return False
        return True
    except Exception as e:
        print(f"Error configuring Gemini API: {e}")
        return False

def get_gemini_response(system_prompt, user_input):
    try:
        api_key = os.getenv("GOOGLE_API_KEY")
        model = genai.Client().models
        
        current_datetime = datetime.now()
        datetime_context = f"""
        Current System Date and Time Information:
        - Current Date: {current_datetime.strftime('%Y-%m-%d')}
        - Current Time: {current_datetime.strftime('%H:%M:%S')}
        - Day of Week: {current_datetime.strftime('%A')}
        - Full DateTime: {current_datetime.strftime('%Y-%m-%d %H:%M:%S %Z')}
        - Timestamp: {current_datetime.timestamp()}
        """
        enhanced_user_input = datetime_context + user_input
        
        response = model.generate_content(
            model="gemini-2.0-flash",
            contents=enhanced_user_input,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.0,
                max_output_tokens=600
            )
        )
        return response.text
    except Exception as e:
        print(f"Error getting response from Gemini API: {e}")
        return f"Error: {str(e)}"

def process_response(response):
    if response.startswith("Query:"):
        query = response[len("Query:"):].strip()
        return {"type": "query", "content": query}
    elif response.startswith("Others:"):
        message = response[len("Others:"):].strip()
        return {"type": "others", "content": message}
    elif response.startswith("Error:"):
        error = response[len("Error:"):].strip()
        return {"type": "error", "content": error}
    else:
        return {"type": "unknown", "content": response}

def execute_mongo_query(query, database_url, database_name, output_file=None):
    try:
        if not database_name:
            raise RuntimeError("DATABASE_NAME not set")
        
        output_dir = Path("Results")
        output_dir.mkdir(exist_ok=True)
        output_file_path = (output_dir / "Report.json") if output_file is None else Path(output_file)
        
        print(f"[Query Execution] Starting query execution with {QUERY_TIMEOUT} second timeout...")
        execution_start = time.time()
        
        total_count = get_total_count(query, database_url, database_name)
        
        if total_count is None or total_count <= BATCH_SIZE:
            print(f"[Query Execution] Executing query in single batch...")
            data = execute_mongo_query_batch(query, database_url, database_name)
            
            # Check if the result contains timeout error
            if isinstance(data, list) and len(data) > 0 and isinstance(data[0], dict) and data[0].get("error") == "QUERY_TIMEOUT":
                print(f"[Query Execution] Query execution timed out after {QUERY_TIMEOUT} seconds")
                safe_write_file(output_file_path, data)
                return str(output_file_path)
            
            actual_count = len(data) if isinstance(data, list) else 1
            print(f"[Query Execution] Completed. Retrieved {actual_count} records in {time.time() - execution_start:.2f} seconds")
        else:
            print(f"[Query Execution] Large dataset detected ({total_count:,} records). Using batch processing with batch size: {BATCH_SIZE:,}")
            
            all_data = []
            processed_count = 0
            batch_num = 1
            total_batches = math.ceil(total_count / BATCH_SIZE)
            
            for skip in range(0, total_count, BATCH_SIZE):
                batch_start = time.time()
                current_limit = min(BATCH_SIZE, total_count - skip)
                print(f"[Query Execution] Processing batch {batch_num}/{total_batches} (records {skip + 1:,} to {skip + current_limit:,})")
                
                batch_data = execute_mongo_query_batch(query, database_url, database_name, skip, current_limit)
                
                # Check if batch timed out
                if isinstance(batch_data, list) and len(batch_data) > 0 and isinstance(batch_data[0], dict) and batch_data[0].get("error") == "QUERY_TIMEOUT":
                    print(f"[Query Execution] Batch {batch_num} timed out. Stopping processing...")
                    all_data.extend(batch_data)  # Include the timeout error in results
                    break
                
                if isinstance(batch_data, list):
                    if len(batch_data) == 0:
                        print(f"[Query Execution] No more data found. Stopping batch processing.")
                        break
                    
                    all_data.extend(batch_data)
                    processed_count += len(batch_data)
                    
                    print(f"[Query Execution] Batch {batch_num} returned {len(batch_data)} records")
                    
                else:
                    all_data.append(batch_data)
                    processed_count += 1
                
                batch_time = time.time() - batch_start
                print(f"[Query Execution] Batch {batch_num} completed in {batch_time:.2f}s. Total processed: {processed_count:,}")
                
                batch_num += 1
                
                # Stop if we got fewer records than expected (end of data)
                if isinstance(batch_data, list) and len(batch_data) < current_limit:
                    print(f"[Query Execution] Received fewer records than expected. Processing complete.")
                    break
                
                # Safety check to prevent infinite loops
                if processed_count >= total_count:
                    print(f"[Query Execution] Reached expected total count. Processing complete.")
                    break
            
            data = all_data
            total_time = time.time() - execution_start
            print(f"[Query Execution] Batch processing completed. Total records: {len(data):,}, Total time: {total_time:.2f}s")
            
            # Verification check
            if len(data) != total_count:
                print(f"[Query Execution] WARNING: Expected {total_count:,} records but got {len(data):,} records")
        
        if not safe_write_file(output_file_path, data):
            with open(output_file_path, "w", encoding='utf-8', errors='replace') as f:
                f.write(str(data))
        
        return str(output_file_path)
        
    except Exception as e:
        print(f"[Query Execution] Error executing MongoDB query: {e}")
        error_data = [{"error": "QUERY_EXECUTION_FAILED", "message": str(e)}]
        safe_write_file(output_file_path, error_data)
        return str(output_file_path)

def safe_convert_value(value):
    try:
        if value is None:
            return "NULL"
        elif isinstance(value, (str, int, float, bool)):
            return value
        elif isinstance(value, (dict, list)):
            return json.dumps(value, default=str, ensure_ascii=False)
        else:
            return str(value)
    except Exception:
        return "UNDEFINED"

def flatten_json(item, parent_key='', sep='.'):
    items = {}
    try:
        if isinstance(item, dict):
            for k, v in item.items():
                try:
                    safe_key = str(k) if k is not None else "null_key"
                    new_key = f"{parent_key}{sep}{safe_key}" if parent_key else safe_key
                    items.update(flatten_json(v, new_key, sep=sep))
                except Exception as e:
                    items[f"{parent_key}{sep}error_{k}"] = f"UNDEFINED_DUE_TO_ERROR: {str(e)}"
        elif isinstance(item, list):
            for idx, v in enumerate(item):
                try:
                    new_key = f"{parent_key}{sep}{idx}" if parent_key else str(idx)
                    items.update(flatten_json(v, new_key, sep=sep))
                except Exception as e:
                    items[f"{parent_key}{sep}error_{idx}"] = f"UNDEFINED_DUE_TO_ERROR: {str(e)}"
        else:
            items[parent_key] = safe_convert_value(item)
    except Exception as e:
        items[parent_key] = f"UNDEFINED_DUE_TO_ERROR: {str(e)}"
    
    return items

def convert_epochs_in_memory(data):
    """Convert epoch timestamps to dates directly in memory without file I/O"""
    target_fields = {
        'created_at', 'completed_at', 'last_updated_at', 'game_started_at', 
        'game_completed_at', 'startTime', 'endTime', 'updatedAt', 
        'createdAt', 'last_login','updated_at'
    }

    def is_already_date_format(value):
        try:
            if not isinstance(value, str):
                return False
            date_patterns = [
                r'\d{4}-\d{2}-\d{2}',
                r'\d{2}/\d{2}/\d{4}',
                r'\d{4}/\d{2}/\d{2}',
                r'\d{2}-\d{2}-\d{4}',
                r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}',
                r'\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2}',
                r'[A-Z]{3} \d{2}-\d{2}-\d{4} \d{2}:\d{2} [AP]M'
            ]
            for pattern in date_patterns:
                if re.match(pattern, value.strip()):
                    return True
            return False
        except:
            return False

    def is_epoch_timestamp(value):
        try:
            if isinstance(value, (int, float)) and value > 1000000000 and value < 10000000000000:
                return True
            elif isinstance(value, str) and value.isdigit():
                num_val = int(value)
                return num_val > 1000000000 and num_val < 10000000000000
            return False
        except:
            return False

    def convert_epoch_to_datetime(timestamp):
        try:
            if isinstance(timestamp, str):
                timestamp = int(timestamp)
            
            if timestamp > 10000000000:
                timestamp = timestamp / 1000
            
            dt = datetime.fromtimestamp(timestamp)
            return dt.strftime('%d-%m-%Y %I:%M %p %A').upper()
        except:
            return timestamp

    def process_data_recursive(data_item):
        try:
            if isinstance(data_item, dict):
                for key, value in data_item.items():
                    if key in target_fields:
                        if not is_already_date_format(value) and is_epoch_timestamp(value):
                            data_item[key] = convert_epoch_to_datetime(value)
                    elif isinstance(value, (dict, list)):
                        process_data_recursive(value)
            elif isinstance(data_item, list):
                for item in data_item:
                    process_data_recursive(item)
        except Exception as e:
            pass

    try:
        process_data_recursive(data)
        print(f"[File Conversion] Date conversion completed in memory.")
        return True
    except Exception as e:
        print(f"Error processing dates in memory: {e}")
        return False

def save_converted_json(data, json_path):
    """Save the converted data back to JSON file"""
    try:
        # Create backup of original file
        backup_path = str(json_path).replace('.json', '_backup.json')
        import shutil
        shutil.copy2(json_path, backup_path)
        print(f"[File Conversion] Backup created: {backup_path}")
        
        # Save converted data
        with open(json_path, 'w', encoding='utf-8', errors='replace') as f:
            json.dump(data, f, indent=2, ensure_ascii=False, default=str)
        
        print(f"[File Conversion] JSON file updated with converted dates: {json_path}")
        return True
    except Exception as e:
        print(f"Error saving converted JSON: {e}")
        return False

def convert_json_to_xlsx_and_txt(json_path):
    try:
        print(f"[File Conversion] Starting conversion of results to Excel and Text formats...")
        conversion_start = time.time()
        
        try:
            print(f"[File Conversion] Loading JSON file: {json_path}")
            
            with open(json_path, 'r', encoding='utf-8', errors='replace') as f:
                data = json.load(f)
                
            # Process epoch conversion directly on the loaded data
            conversion_successful = convert_epochs_in_memory(data)
            
            # Save the converted data back to JSON file
            if conversion_successful:
                save_converted_json(data, json_path)
            
        except json.JSONDecodeError as e:
            print(f"JSON decode error, trying fallback parsing: {e}")
            try:
                content = safe_read_file(json_path)
                if content is None:
                    print("Could not read JSON file")
                    return None, None
                data = safe_json_parse(content)
                
                # Process epoch conversion on fallback data too
                conversion_successful = convert_epochs_in_memory(data)
                if conversion_successful:
                    save_converted_json(data, json_path)
                    
            except Exception as fallback_e:
                print(f"Fallback parsing also failed: {fallback_e}")
                return None, None
        except MemoryError:
            print("File too large to load into memory. Consider processing in smaller batches.")
            return None, None
        except Exception as e:
            print(f"Error loading JSON file: {e}")
            return None, None
        
        if not isinstance(data, list):
            data = [data]
        
        total_records = len(data)
        print(f"[File Conversion] Converting {total_records:,} records...")
        
        flat_data = []
        processed_records = 0
        
        for i, record in enumerate(data):
            try:
                flattened = flatten_json(record)
                flat_data.append(flattened)
                processed_records += 1
                
                if processed_records % 10000 == 0:
                    print(f"[File Conversion] Processed {processed_records:,} records...")
                    
            except Exception as e:
                print(f"Error flattening record {i}: {e}")
                flat_data.append({"error": f"RECORD_FLATTEN_ERROR: {str(e)}"})
        
        fieldnames = set()
        for row in flat_data:
            fieldnames.update(row.keys())
        fieldnames = sorted(fieldnames)
        
        base = Path(json_path).stem
        xlsx_path = Path(json_path).parent / f"{base}.xlsx"
        txt_path = Path(json_path).parent / f"{base}.txt"
        
        try:
            print(f"[File Conversion] Creating Excel file with {len(fieldnames)} columns...")
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Data"
            
            for col_idx, field in enumerate(fieldnames, start=1):
                try:
                    ws.cell(row=1, column=col_idx, value=str(field))
                except Exception as e:
                    ws.cell(row=1, column=col_idx, value=f"HEADER_ERROR_{col_idx}")
            
            excel_batch_size = 5000
            for batch_start in range(0, len(flat_data), excel_batch_size):
                batch_end = min(batch_start + excel_batch_size, len(flat_data))
                print(f"[File Conversion] Writing Excel batch {batch_start + 1:,} to {batch_end:,}")
                
                for i in range(batch_start, batch_end):
                    row_data = flat_data[i]
                    excel_row = i + 2
                    
                    for col_idx, field in enumerate(fieldnames, start=1):
                        try:
                            cell_value = safe_convert_value(row_data.get(field, ""))
                            if isinstance(cell_value, str) and len(cell_value) > 32767:
                                cell_value = cell_value[:32767] + "...[TRUNCATED]"
                            ws.cell(row=excel_row, column=col_idx, value=cell_value)
                        except Exception as e:
                            ws.cell(row=excel_row, column=col_idx, value="UNDEFINED")
            
            wb.save(xlsx_path)
            print(f"[File Conversion] Excel file created successfully")
            
        except Exception as e:
            print(f"Error creating Excel file: {e}")
            xlsx_path = None
        
        try:
            print(f"[File Conversion] Creating text file...")
            with open(txt_path, 'w', encoding='utf-8', errors='replace') as f:
                txt_batch_size = 1000
                for batch_start in range(0, len(flat_data), txt_batch_size):
                    batch_end = min(batch_start + txt_batch_size, len(flat_data))
                    
                    if batch_start % 10000 == 0:
                        print(f"[File Conversion] Writing text batch {batch_start + 1:,} to {batch_end:,}")
                    
                    for i in range(batch_start, batch_end):
                        row = flat_data[i]
                        try:
                            f.write(f"Result {i + 1}:\n")
                            for field in fieldnames:
                                try:
                                    if field in row:
                                        value = safe_convert_value(row[field])
                                        f.write(f"\t{field} : {value}\n")
                                except Exception as e:
                                    f.write(f"\t{field} : UNDEFINED_DUE_TO_ERROR\n")
                            f.write("\n")
                        except Exception as e:
                            f.write(f"Result {i + 1}: ERROR_PROCESSING_RECORD\n\n")
            
            print(f"[File Conversion] Text file created successfully")
            
        except Exception as e:
            print(f"Error creating text file: {e}")
            txt_path = None
        
        conversion_time = time.time() - conversion_start
        print(f"[File Conversion] Conversion completed in {conversion_time:.2f}s")
        
        return str(xlsx_path) if xlsx_path else None, str(txt_path) if txt_path else None
        
    except Exception as e:
        print(f"Error in convert_json_to_xlsx_and_txt: {e}")
        return None, None

def convert_json_file_epochs(json_path):
    try:
        print(f"[JSON Conversion] Converting epochs in JSON file: {json_path}")
        
        with open(json_path, 'r', encoding='utf-8', errors='replace') as f:
            data = json.load(f)
        
        conversion_successful = convert_epochs_in_memory(data)
        
        if conversion_successful:
            save_converted_json(data, json_path)
            print(f"[JSON Conversion] JSON file successfully updated with converted dates")
            return True
        else:
            print(f"[JSON Conversion] Failed to convert epochs in JSON file")
            return False
            
    except Exception as e:
        print(f"Error converting JSON file epochs: {e}")
        return False
    
def execute_mongo_query_batch(query, database_url, database_name, skip=0, limit=None):
    try:
        q = query.strip()
        batch_query = q
        
        if q.startswith('db.') and '.aggregate(' in q:
            # Handle aggregation queries
            js = f"""
                try {{
                    let result = {batch_query};
                    let outputData = [];
                    
                    if (result && typeof result.toArray === 'function') {{
                        outputData = result.toArray();
                    }} else if (Array.isArray(result)) {{
                        outputData = result;
                    }} else if (result) {{
                        outputData = [result];
                    }}
                    
                    // Apply skip and limit for aggregation
                    if ({skip} > 0 || {limit or 'null'} !== null) {{
                        if ({skip} > 0) {{
                            outputData = outputData.slice({skip});
                        }}
                        if ({limit or 'null'} !== null) {{
                            outputData = outputData.slice(0, {limit or 'null'});
                        }}
                    }}
                    
                    print(JSON.stringify(outputData, null, 2));
                }} catch (e) {{
                    print(JSON.stringify([{{"error": "AGGREGATION_ERROR", "message": e.toString(), "query": {json.dumps(q)}}}], null, 2));
                }}
                """
        else:
            if '.find(' in q and skip > 0:
                if '.skip(' in q:
                    import re
                    q = re.sub(r'\.skip\(\d+\)', f'.skip({skip})', q)
                else:
                    q = q.rstrip(';') + f'.skip({skip})'
            
            if '.find(' in q and limit is not None:
                if '.limit(' in q:
                    import re
                    q = re.sub(r'\.limit\(\d+\)', f'.limit({limit})', q)
                else:
                    q = q.rstrip(';') + f'.limit({limit})'
            
            js = f"""
                try {{
                    let resultCursor = {q};
                    let outputData;
                    
                    if (resultCursor && typeof resultCursor.toArray === 'function') {{
                        outputData = resultCursor.toArray();
                    }} else if (Array.isArray(resultCursor)) {{
                        outputData = resultCursor;
                    }} else {{
                        outputData = [resultCursor];
                    }}
                    
                    print(JSON.stringify(outputData, null, 2));
                }} catch (e) {{
                    print(JSON.stringify([{{"error": "QUERY_EXECUTION_ERROR", "message": e.toString(), "query": {json.dumps(query)}}}], null, 2));
                }}
                """
        
        js = js.replace('print(JSON.stringify(outputData, null, 2));', '''
                    function mongoReplacer(key, value) {
                        try {
                            if (value instanceof ObjectId) {
                                return { $oid: value.toString() };
                            } else if (value instanceof Date) {
                                return { $date: value.toISOString() };
                            } else if (value instanceof NumberLong) {
                                return { $numberLong: value.toString() };
                            } else if (value instanceof NumberDecimal) {
                                return { $numberDecimal: value.toString() };
                            } else if (value instanceof BinData) {
                                return { $binary: { base64: value.toString("base64"), subType: value.subType.toString(16) } };
                            }
                            return value;
                        } catch (e) {
                            return "CONVERSION_ERROR";
                        }
                    }
                    
                    print(JSON.stringify(outputData, mongoReplacer, 2));
                ''')
        
        with tempfile.NamedTemporaryFile(suffix=".js", mode="w", encoding="utf-8", delete=False) as tmp:
            tmp.write(js)
            tmp_path = tmp.name
        
        try:
            cmd = ["mongosh", database_url, "--quiet", "--file", tmp_path]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, 
                                  text=True, encoding='utf-8', errors='replace')
            
            # ADD TIMEOUT HERE - This is the key change
            try:
                stdout, stderr = proc.communicate(timeout=QUERY_TIMEOUT)
            except subprocess.TimeoutExpired:
                print(f"Query batch timed out after {QUERY_TIMEOUT} seconds. Terminating process...")
                proc.kill()
                proc.wait()
                return [{"error": "QUERY_TIMEOUT", "message": f"Query execution exceeded {QUERY_TIMEOUT} seconds limit"}]
            
            if proc.returncode != 0:
                print(f"MongoDB command failed with return code {proc.returncode}")
                print(f"STDERR: {stderr}")
                raise Exception(f"MongoDB query failed: {stderr.strip()}")
            
            if not stdout.strip():
                print("No output received from MongoDB")
                return []
            
            data = safe_json_parse(stdout.strip())
            return data if isinstance(data, list) else [data]
            
        finally:
            try:
                os.unlink(tmp_path)
            except:
                pass
                
    except subprocess.TimeoutExpired:
        print(f"Query execution timed out after {QUERY_TIMEOUT} seconds")
        return [{"error": "QUERY_TIMEOUT", "message": f"Query execution exceeded {QUERY_TIMEOUT} seconds limit"}]
    except Exception as e:
        print(f"Error in batch query execution: {e}")
        return [{"error": "BATCH_QUERY_FAILED", "message": str(e)}]

# 3. Update the get_total_count function to include timeout
def get_total_count(query, database_url, database_name):
    try:
        q = query.strip()
        
        # For aggregation queries, getting count is more complex
        if q.startswith('db.') and '.aggregate(' in q:
            # Extract collection name from aggregation query
            # This is a simplified approach - you might need to make it more robust
            try:
                collection_match = q.split('.aggregate(')[0].replace('db.', '')
                
                # Create a count version of the aggregation
                count_js = f"""
                    try {{
                        // Try to get count by adding $count stage
                        let pipeline = {q.split('.aggregate(')[1].rstrip(')')};
                        pipeline.push({{"$count": "total"}});
                        let countResult = db.{collection_match}.aggregate(pipeline).toArray();
                        
                        if (countResult.length > 0) {{
                            print(JSON.stringify({{"total_count": countResult[0].total}}));
                        }} else {{
                            print(JSON.stringify({{"total_count": 0}}));
                        }}
                    }} catch (e) {{
                        // Fallback: just execute the original query and count results
                        try {{
                            let result = {q}.toArray();
                            print(JSON.stringify({{"total_count": result.length}}));
                        }} catch (e2) {{
                            print(JSON.stringify({{"error": "COUNT_ERROR", "message": e2.toString()}}));
                        }}
                    }}
                    """
            except:
                # Fallback for complex queries
                count_js = f"""
                    try {{
                        let result = {q}.toArray();
                        print(JSON.stringify({{"total_count": result.length}}));
                    }} catch (e) {{
                        print(JSON.stringify({{"error": "COUNT_ERROR", "message": e.toString()}}));
                    }}
                    """
        else:
            # Handle regular find queries
            count_js = f"""
                try {{
                    let count = ({q}).count();
                    print(JSON.stringify({{"total_count": count}}));
                }} catch (e) {{
                    print(JSON.stringify({{"error": "COUNT_ERROR", "message": e.toString()}}));
                }}
                """
        
        with tempfile.NamedTemporaryFile(suffix=".js", mode="w", encoding="utf-8", delete=False) as tmp:
            tmp.write(count_js)
            tmp_path = tmp.name
        
        try:
            cmd = ["mongosh", database_url, "--quiet", "--file", tmp_path]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, 
                                  text=True, encoding='utf-8', errors='replace')
            
            # ADD TIMEOUT HERE - Changed from 60 to QUERY_TIMEOUT
            try:
                stdout, stderr = proc.communicate(timeout=QUERY_TIMEOUT)
            except subprocess.TimeoutExpired:
                print(f"Count query timed out after {QUERY_TIMEOUT} seconds. Terminating process...")
                proc.kill()
                proc.wait()
                return None
            
            if proc.returncode == 0 and stdout.strip():
                result = safe_json_parse(stdout.strip())
                if isinstance(result, dict) and "total_count" in result:
                    return result["total_count"]
        finally:
            try:
                os.unlink(tmp_path)
            except:
                pass
                
        return None
    except Exception as e:
        print(f"Error getting total count: {e}")
        return None
    
def get_total_count(query, database_url, database_name):
    try:
        q = query.strip()
        
        # For aggregation queries, getting count is more complex
        if q.startswith('db.') and '.aggregate(' in q:
            # Extract collection name from aggregation query
            # This is a simplified approach - you might need to make it more robust
            try:
                collection_match = q.split('.aggregate(')[0].replace('db.', '')
                
                # Create a count version of the aggregation
                count_js = f"""
                    try {{
                        // Try to get count by adding $count stage
                        let pipeline = {q.split('.aggregate(')[1].rstrip(')')};
                        pipeline.push({{"$count": "total"}});
                        let countResult = db.{collection_match}.aggregate(pipeline).toArray();
                        
                        if (countResult.length > 0) {{
                            print(JSON.stringify({{"total_count": countResult[0].total}}));
                        }} else {{
                            print(JSON.stringify({{"total_count": 0}}));
                        }}
                    }} catch (e) {{
                        // Fallback: just execute the original query and count results
                        try {{
                            let result = {q}.toArray();
                            print(JSON.stringify({{"total_count": result.length}}));
                        }} catch (e2) {{
                            print(JSON.stringify({{"error": "COUNT_ERROR", "message": e2.toString()}}));
                        }}
                    }}
                    """
            except:
                # Fallback for complex queries
                count_js = f"""
                    try {{
                        let result = {q}.toArray();
                        print(JSON.stringify({{"total_count": result.length}}));
                    }} catch (e) {{
                        print(JSON.stringify({{"error": "COUNT_ERROR", "message": e.toString()}}));
                    }}
                    """
        else:
            # Handle regular find queries
            count_js = f"""
                try {{
                    let count = ({q}).count();
                    print(JSON.stringify({{"total_count": count}}));
                }} catch (e) {{
                    print(JSON.stringify({{"error": "COUNT_ERROR", "message": e.toString()}}));
                }}
                """
        
        with tempfile.NamedTemporaryFile(suffix=".js", mode="w", encoding="utf-8", delete=False) as tmp:
            tmp.write(count_js)
            tmp_path = tmp.name
        
        try:
            cmd = ["mongosh", database_url, "--quiet", "--file", tmp_path]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, 
                                  text=True, encoding='utf-8', errors='replace')
            stdout, stderr = proc.communicate(timeout=60)
            
            if proc.returncode == 0 and stdout.strip():
                result = safe_json_parse(stdout.strip())
                if isinstance(result, dict) and "total_count" in result:
                    return result["total_count"]
        finally:
            try:
                os.unlink(tmp_path)
            except:
                pass
                
        return None
    except Exception as e:
        print(f"Error getting total count: {e}")
        return None
    
def execute_mongo_query_batch(query, database_url, database_name, skip=0, limit=None):
    try:
        q = query.strip()
        batch_query = q
        
        if q.startswith('db.') and '.aggregate(' in q:
            # Handle aggregation queries
            js = f"""
                try {{
                    let result = {batch_query};
                    let outputData = [];
                    
                    if (result && typeof result.toArray === 'function') {{
                        outputData = result.toArray();
                    }} else if (Array.isArray(result)) {{
                        outputData = result;
                    }} else if (result) {{
                        outputData = [result];
                    }}
                    
                    // Apply skip and limit for aggregation
                    if ({skip} > 0 || {limit or 'null'} !== null) {{
                        if ({skip} > 0) {{
                            outputData = outputData.slice({skip});
                        }}
                        if ({limit or 'null'} !== null) {{
                            outputData = outputData.slice(0, {limit or 'null'});
                        }}
                    }}
                    
                    print(JSON.stringify(outputData, null, 2));
                }} catch (e) {{
                    print(JSON.stringify([{{"error": "AGGREGATION_ERROR", "message": e.toString(), "query": {json.dumps(q)}}}], null, 2));
                }}
                """
        else:
            if '.find(' in q and skip > 0:
                if '.skip(' in q:
                    import re
                    q = re.sub(r'\.skip\(\d+\)', f'.skip({skip})', q)
                else:
                    q = q.rstrip(';') + f'.skip({skip})'
            
            if '.find(' in q and limit is not None:
                if '.limit(' in q:
                    import re
                    q = re.sub(r'\.limit\(\d+\)', f'.limit({limit})', q)
                else:
                    q = q.rstrip(';') + f'.limit({limit})'
            
            js = f"""
                try {{
                    let resultCursor = {q};
                    let outputData;
                    
                    if (resultCursor && typeof resultCursor.toArray === 'function') {{
                        outputData = resultCursor.toArray();
                    }} else if (Array.isArray(resultCursor)) {{
                        outputData = resultCursor;
                    }} else {{
                        outputData = [resultCursor];
                    }}
                    
                    print(JSON.stringify(outputData, null, 2));
                }} catch (e) {{
                    print(JSON.stringify([{{"error": "QUERY_EXECUTION_ERROR", "message": e.toString(), "query": {json.dumps(query)}}}], null, 2));
                }}
                """
        
        js = js.replace('print(JSON.stringify(outputData, null, 2));', '''
                    function mongoReplacer(key, value) {
                        try {
                            if (value instanceof ObjectId) {
                                return { $oid: value.toString() };
                            } else if (value instanceof Date) {
                                return { $date: value.toISOString() };
                            } else if (value instanceof NumberLong) {
                                return { $numberLong: value.toString() };
                            } else if (value instanceof NumberDecimal) {
                                return { $numberDecimal: value.toString() };
                            } else if (value instanceof BinData) {
                                return { $binary: { base64: value.toString("base64"), subType: value.subType.toString(16) } };
                            }
                            return value;
                        } catch (e) {
                            return "CONVERSION_ERROR";
                        }
                    }
                    
                    print(JSON.stringify(outputData, mongoReplacer, 2));
                ''')
        
        with tempfile.NamedTemporaryFile(suffix=".js", mode="w", encoding="utf-8", delete=False) as tmp:
            tmp.write(js)
            tmp_path = tmp.name
        
        try:
            cmd = ["mongosh", database_url, "--quiet", "--file", tmp_path]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, 
                                  text=True, encoding='utf-8', errors='replace')
            
            # ADD TIMEOUT HERE - This is the key change
            try:
                stdout, stderr = proc.communicate(timeout=QUERY_TIMEOUT)
            except subprocess.TimeoutExpired:
                print(f"Query batch timed out after {QUERY_TIMEOUT} seconds. Terminating process...")
                proc.kill()
                proc.wait()
                return [{"error": "QUERY_TIMEOUT", "message": f"Query execution exceeded {QUERY_TIMEOUT} seconds limit"}]
            
            if proc.returncode != 0:
                print(f"MongoDB command failed with return code {proc.returncode}")
                print(f"STDERR: {stderr}")
                raise Exception(f"MongoDB query failed: {stderr.strip()}")
            
            if not stdout.strip():
                print("No output received from MongoDB")
                return []
            
            data = safe_json_parse(stdout.strip())
            return data if isinstance(data, list) else [data]
            
        finally:
            try:
                os.unlink(tmp_path)
            except:
                pass
                
    except subprocess.TimeoutExpired:
        print(f"Query execution timed out after {QUERY_TIMEOUT} seconds")
        return [{"error": "QUERY_TIMEOUT", "message": f"Query execution exceeded {QUERY_TIMEOUT} seconds limit"}]
    except Exception as e:
        print(f"Error in batch query execution: {e}")
        return [{"error": "BATCH_QUERY_FAILED", "message": str(e)}]

# 3. Update the get_total_count function to include timeout
def get_total_count(query, database_url, database_name):
    try:
        q = query.strip()
        
        # For aggregation queries, getting count is more complex
        if q.startswith('db.') and '.aggregate(' in q:
            # Extract collection name from aggregation query
            # This is a simplified approach - you might need to make it more robust
            try:
                collection_match = q.split('.aggregate(')[0].replace('db.', '')
                
                # Create a count version of the aggregation
                count_js = f"""
                    try {{
                        // Try to get count by adding $count stage
                        let pipeline = {q.split('.aggregate(')[1].rstrip(')')};
                        pipeline.push({{"$count": "total"}});
                        let countResult = db.{collection_match}.aggregate(pipeline).toArray();
                        
                        if (countResult.length > 0) {{
                            print(JSON.stringify({{"total_count": countResult[0].total}}));
                        }} else {{
                            print(JSON.stringify({{"total_count": 0}}));
                        }}
                    }} catch (e) {{
                        // Fallback: just execute the original query and count results
                        try {{
                            let result = {q}.toArray();
                            print(JSON.stringify({{"total_count": result.length}}));
                        }} catch (e2) {{
                            print(JSON.stringify({{"error": "COUNT_ERROR", "message": e2.toString()}}));
                        }}
                    }}
                    """
            except:
                # Fallback for complex queries
                count_js = f"""
                    try {{
                        let result = {q}.toArray();
                        print(JSON.stringify({{"total_count": result.length}}));
                    }} catch (e) {{
                        print(JSON.stringify({{"error": "COUNT_ERROR", "message": e.toString()}}));
                    }}
                    """
        else:
            # Handle regular find queries
            count_js = f"""
                try {{
                    let count = ({q}).count();
                    print(JSON.stringify({{"total_count": count}}));
                }} catch (e) {{
                    print(JSON.stringify({{"error": "COUNT_ERROR", "message": e.toString()}}));
                }}
                """
        
        with tempfile.NamedTemporaryFile(suffix=".js", mode="w", encoding="utf-8", delete=False) as tmp:
            tmp.write(count_js)
            tmp_path = tmp.name
        
        try:
            cmd = ["mongosh", database_url, "--quiet", "--file", tmp_path]
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, 
                                  text=True, encoding='utf-8', errors='replace')
            
            # ADD TIMEOUT HERE - Changed from 60 to QUERY_TIMEOUT
            try:
                stdout, stderr = proc.communicate(timeout=QUERY_TIMEOUT)
            except subprocess.TimeoutExpired:
                print(f"Count query timed out after {QUERY_TIMEOUT} seconds. Terminating process...")
                proc.kill()
                proc.wait()
                return None
            
            if proc.returncode == 0 and stdout.strip():
                result = safe_json_parse(stdout.strip())
                if isinstance(result, dict) and "total_count" in result:
                    return result["total_count"]
        finally:
            try:
                os.unlink(tmp_path)
            except:
                pass
                
        return None
    except Exception as e:
        print(f"Error getting total count: {e}")
        return None

# 4. Update the execute_mongo_query function to handle timeout errors better
def execute_mongo_query(query, database_url, database_name, output_file=None):
    try:
        if not database_name:
            raise RuntimeError("DATABASE_NAME not set")
        
        output_dir = Path("Results")
        output_dir.mkdir(exist_ok=True)
        output_file_path = (output_dir / "Report.json") if output_file is None else Path(output_file)
        
        print(f"[Query Execution] Starting query execution with {QUERY_TIMEOUT} second timeout...")
        execution_start = time.time()
        
        total_count = get_total_count(query, database_url, database_name)
        
        if total_count is None or total_count <= BATCH_SIZE:
            print(f"[Query Execution] Executing query in single batch...")
            data = execute_mongo_query_batch(query, database_url, database_name)
            
            # Check if the result contains timeout error
            if isinstance(data, list) and len(data) > 0 and isinstance(data[0], dict) and data[0].get("error") == "QUERY_TIMEOUT":
                print(f"[Query Execution] Query execution timed out after {QUERY_TIMEOUT} seconds")
                safe_write_file(output_file_path, data)
                return str(output_file_path)
            
            actual_count = len(data) if isinstance(data, list) else 1
            print(f"[Query Execution] Completed. Retrieved {actual_count} records in {time.time() - execution_start:.2f} seconds")
        else:
            print(f"[Query Execution] Large dataset detected ({total_count:,} records). Using batch processing with batch size: {BATCH_SIZE:,}")
            
            all_data = []
            processed_count = 0
            batch_num = 1
            total_batches = math.ceil(total_count / BATCH_SIZE)
            
            for skip in range(0, total_count, BATCH_SIZE):
                batch_start = time.time()
                current_limit = min(BATCH_SIZE, total_count - skip)
                print(f"[Query Execution] Processing batch {batch_num}/{total_batches} (records {skip + 1:,} to {skip + current_limit:,})")
                
                batch_data = execute_mongo_query_batch(query, database_url, database_name, skip, current_limit)
                
                # Check if batch timed out
                if isinstance(batch_data, list) and len(batch_data) > 0 and isinstance(batch_data[0], dict) and batch_data[0].get("error") == "QUERY_TIMEOUT":
                    print(f"[Query Execution] Batch {batch_num} timed out. Stopping processing...")
                    all_data.extend(batch_data)  # Include the timeout error in results
                    break
                
                if isinstance(batch_data, list):
                    if len(batch_data) == 0:
                        print(f"[Query Execution] No more data found. Stopping batch processing.")
                        break
                    
                    all_data.extend(batch_data)
                    processed_count += len(batch_data)
                    
                    print(f"[Query Execution] Batch {batch_num} returned {len(batch_data)} records")
                    
                else:
                    all_data.append(batch_data)
                    processed_count += 1
                
                batch_time = time.time() - batch_start
                print(f"[Query Execution] Batch {batch_num} completed in {batch_time:.2f}s. Total processed: {processed_count:,}")
                
                batch_num += 1
                
                # Stop if we got fewer records than expected (end of data)
                if isinstance(batch_data, list) and len(batch_data) < current_limit:
                    print(f"[Query Execution] Received fewer records than expected. Processing complete.")
                    break
                
                # Safety check to prevent infinite loops
                if processed_count >= total_count:
                    print(f"[Query Execution] Reached expected total count. Processing complete.")
                    break
            
            data = all_data
            total_time = time.time() - execution_start
            print(f"[Query Execution] Batch processing completed. Total records: {len(data):,}, Total time: {total_time:.2f}s")
            
            # Verification check
            if len(data) != total_count:
                print(f"[Query Execution] WARNING: Expected {total_count:,} records but got {len(data):,} records")
        
        if not safe_write_file(output_file_path, data):
            with open(output_file_path, "w", encoding='utf-8', errors='replace') as f:
                f.write(str(data))
        
        return str(output_file_path)
        
    except Exception as e:
        print(f"[Query Execution] Error executing MongoDB query: {e}")
        error_data = [{"error": "QUERY_EXECUTION_FAILED", "message": str(e)}]
        safe_write_file(output_file_path, error_data)
        return str(output_file_path)

# 5. Update the estimate_query_time function timeout (change from 30 to QUERY_TIMEOUT)
def estimate_query_time(query, database_url, database_name):
    estimation_start = time.time()
    
    def run_estimation():
        try:
            print(f"[Query Estimation] Starting estimation for aggregation query...")
            
            q = query.strip()
            
            # For aggregation queries, estimation is different
            if q.startswith('db.') and '.aggregate(' in q:
                estimation_query = f"""
                try {{
                    let startTime = new Date();
                    
                    // Try to get a sample first
                    let samplePipeline = {q.split('.aggregate(')[1].rstrip(')')};
                    samplePipeline.push({{"$limit": 1}});
                    let collection = {q.split('.aggregate(')[0]};
                    let sampleResult = collection.aggregate(samplePipeline).toArray();
                    
                    let sampleEndTime = new Date();
                    let sampleTime = sampleEndTime - startTime;
                    
                    // Try to get count
                    let countPipeline = {q.split('.aggregate(')[1].rstrip(')')};
                    countPipeline.push({{"$count": "total"}});
                    let countResult = collection.aggregate(countPipeline).toArray();
                    
                    let countEndTime = new Date();
                    let countTime = countEndTime - sampleEndTime;
                    
                    let estimatedCount = countResult.length > 0 ? countResult[0].total : 0;
                    
                    print(JSON.stringify({{
                        "sample_time_ms": sampleTime,
                        "count_time_ms": countTime,
                        "estimated_count": estimatedCount,
                        "has_data": sampleResult.length > 0,
                        "query_type": "aggregation"
                    }}));
                }} catch (e) {{
                    // Fallback estimation
                    try {{
                        let startTime = new Date();
                        let result = {q}.toArray();
                        let endTime = new Date();
                        let totalTime = endTime - startTime;
                        
                        print(JSON.stringify({{
                            "sample_time_ms": totalTime,
                            "count_time_ms": 0,
                            "estimated_count": result.length,
                            "has_data": result.length > 0,
                            "query_type": "aggregation_fallback"
                        }}));
                    }} catch (e2) {{
                        print(JSON.stringify({{
                            "error": "ESTIMATION_ERROR", 
                            "message": e2.toString(),
                            "estimated_count": 0,
                            "sample_time_ms": 0,
                            "count_time_ms": 0
                        }}));
                    }}
                }}
                """
            else:
                # Original estimation for find queries
                estimation_query = f"""
                try {{
                    let startTime = new Date();
                    let sampleResult = {q}.limit(1);
                    let sampleData = sampleResult.toArray();
                    let sampleEndTime = new Date();
                    let sampleTime = sampleEndTime - startTime;
                    
                    let countResult = {q}.count();
                    let countEndTime = new Date();
                    let countTime = countEndTime - sampleEndTime;
                    
                    print(JSON.stringify({{
                        "sample_time_ms": sampleTime,
                        "count_time_ms": countTime,
                        "estimated_count": countResult,
                        "has_data": sampleData.length > 0
                    }}));
                }} catch (e) {{
                    print(JSON.stringify({{
                        "error": "ESTIMATION_ERROR",
                        "message": e.toString(),
                        "estimated_count": 0,
                        "sample_time_ms": 0,
                        "count_time_ms": 0
                    }}));
                }}
                """
            
            with tempfile.NamedTemporaryFile(suffix=".js", mode="w", encoding="utf-8", delete=False) as tmp:
                tmp.write(estimation_query)
                tmp_path = tmp.name
            
            try:
                cmd = ["mongosh", database_url, "--quiet", "--file", tmp_path]
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, 
                                      text=True, encoding='utf-8', errors='replace')
                
                # CHANGE TIMEOUT FROM 30 TO QUERY_TIMEOUT
                try:
                    stdout, stderr = proc.communicate(timeout=QUERY_TIMEOUT)
                except subprocess.TimeoutExpired:
                    print(f"[Query Estimation] Estimation timed out after {QUERY_TIMEOUT} seconds")
                    proc.kill()
                    proc.wait()
                    return
                
                if proc.returncode == 0 and stdout.strip():
                    estimation_data = safe_json_parse(stdout.strip())
                    if isinstance(estimation_data, dict) and "estimated_count" in estimation_data:
                        count = estimation_data.get("estimated_count", 0)
                        sample_time = estimation_data.get("sample_time_ms", 0)
                        count_time = estimation_data.get("count_time_ms", 0)
                        query_type = estimation_data.get("query_type", "unknown")
                        
                        if count > 1000:
                            if query_type == "aggregation":
                                print(f"[Query Estimation] Processing aggregation with {count:,} results. This may take some time...")
                            else:
                                batches = math.ceil(count / BATCH_SIZE)
                                base_time_per_batch = max(sample_time, 100)
                                estimated_total_seconds = (batches * base_time_per_batch + count_time) / 1000
                                
                                if estimated_total_seconds > 60:
                                    minutes = int(estimated_total_seconds // 60)
                                    seconds = int(estimated_total_seconds % 60)
                                    print(f"[Query Estimation] Processing {count:,} records in {batches} batches. Estimated time: {minutes}m {seconds}s")
                                else:
                                    print(f"[Query Estimation] Processing {count:,} records in {batches} batches. Estimated time: {int(estimated_total_seconds)}s")
                        else:
                            print(f"[Query Estimation] Processing records. Expected completion shortly.")
                
            finally:
                try:
                    os.unlink(tmp_path)
                except:
                    pass
                    
        except Exception as e:
            current_time = time.time()
            if current_time - estimation_start >= QUERY_TIMEOUT:
                print(f"[Query Estimation] Unable to estimate query time: {str(e)}")
    
    threading.Thread(target=run_estimation, daemon=True).start()

def safe_json_parse(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        print(f"JSON decode error: {e}")
        print(f"Problematic text (first 500 chars): {text[:500]}")
        
        # Try to clean the text
        try:
            # Remove any potential control characters or invalid JSON
            cleaned_text = ''.join(char for char in text if char.isprintable() or char.isspace())
            return json.loads(cleaned_text)
        except json.JSONDecodeError:
            pass
        
        # Try to extract JSON array
        try:
            start = text.find('[')
            end = text.rfind(']') + 1
            if start != -1 and end > start:
                json_part = text[start:end]
                return json.loads(json_part)
        except (json.JSONDecodeError, ValueError):
            pass
        
        # Try to extract JSON object
        try:
            start = text.find('{')
            end = text.rfind('}') + 1
            if start != -1 and end > start:
                json_part = text[start:end]
                return json.loads(json_part)
        except (json.JSONDecodeError, ValueError):
            pass
        
        # Try line by line parsing for multiple JSON objects
        try:
            lines = text.strip().split('\n')
            results = []
            for line in lines:
                line = line.strip()
                if line and (line.startswith('{') or line.startswith('[')):
                    try:
                        parsed = json.loads(line)
                        results.append(parsed)
                    except:
                        continue
            if results:
                return results if len(results) > 1 else results[0]
        except:
            pass
        
        print("Could not parse JSON, returning error structure")
        return [{"error": "JSON_PARSE_ERROR", "raw_output": text[:1000]}]