# 🗃️ Database Query Chatbot

<div align="center">

![MongoDB](https://img.shields.io/badge/MongoDB-4EA94B?style=for-the-badge&logo=mongodb&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-000000?style=for-the-badge&logo=flask&logoColor=white)
![Google Gemini](https://img.shields.io/badge/Google%20Gemini-8E75B2?style=for-the-badge&logo=google&logoColor=white)

**An AI-powered chatbot that converts natural language questions into MongoDB queries using Google Gemini AI.**

[Features](#-features) •
[Demo](#-demo) •
[Installation](#-installation) •
[Usage](#-usage) •
[Tech Stack](#-tech-stack)

</div>

---

## ✨ Features

- 🤖 **Natural Language Processing** — Ask questions in plain English, get MongoDB queries automatically
- 🔍 **Automatic Schema Detection** — Analyzes your database structure and generates context-aware prompts
- ⚡ **Real-time Query Execution** — Executes generated queries directly on your MongoDB database
- 📊 **Multi-format Export** — Download results in JSON, Excel (XLSX), or Text format
- 🎨 **Modern Chat Interface** — Beautiful, responsive dark-themed UI with typing indicators
- 🔐 **Secure Configuration** — Environment-based credential management with automatic hashing
- 📈 **Large Dataset Handling** — Efficient batch processing for handling massive query results (50,000+ records)
- ⏱️ **Query Time Estimation** — Real-time estimation of query execution time
- 🔄 **Smart Caching** — Detects database configuration changes and regenerates prompts only when needed

---


<div align="center">

### Chat Interface
Ask natural language questions about your database:

```
👤 User: "Show me all users who registered in the last 30 days"
🤖 Bot: Executes MongoDB aggregation query and returns results
```

### Query Results
- View results in an interactive table
- Toggle between Summary and Table views
- Download complete datasets in your preferred format

</div>

---

## 🚀 Installation

### Prerequisites

- Python 3.8 or higher
- MongoDB database (local or cloud-hosted like MongoDB Atlas)
- Google Gemini API key

### Step 1: Clone the Repository

```bash
git clone https://github.com/yourusername/Database-Query-Chatbot.git
cd Database-Query-Chatbot
```

### Step 2: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 3: Configure Environment Variables

Create a `.env` file inside the `Database_Credentials` folder:

```env
# MongoDB Connection
MONGODB_DATABASE_URL=mongodb+srv://username:password@cluster.mongodb.net/
DATABASE_NAME=your_database_name

# Google Gemini API Key
GOOGLE_API_KEY=your_gemini_api_key

# Optional: Flask Configuration
FLASK_HOST=0.0.0.0
FLASK_PORT=5000
```

### Step 4: Run the Application

```bash
python app.py
```

The application will:
1. 🔗 Connect to your MongoDB database
2. 📊 Analyze database schema and generate AI prompts
3. 🚀 Launch the web interface at `http://127.0.0.1:5000`

---

## 💡 Usage

### Asking Questions

Simply type your question in natural language:

| Question | What Happens |
|----------|--------------|
| "Show all products with price greater than 100" | Generates and executes a `find` query |
| "Count users by country" | Creates an aggregation pipeline |
| "Get the top 10 highest selling items" | Builds a sorted, limited query |
| "Find orders placed in December 2024" | Constructs date-range filters |

### Downloading Results

After receiving query results, you can:
- 📄 **View Results** — Interactive table with pagination
- 📥 **Download as Excel** — Complete dataset in `.xlsx` format
- 📥 **Download as JSON** — Raw data for programmatic use
- 📥 **Download as Text** — Human-readable formatted output

---

## 🛠️ Tech Stack

| Category | Technology |
|----------|------------|
| **Backend** | Python, Flask |
| **AI/LLM** | Google Gemini AI |
| **Database** | MongoDB, PyMongo |
| **Frontend** | HTML, TailwindCSS, JavaScript |
| **Data Export** | OpenPyXL (Excel), JSON |

---

## 📁 Project Structure

```
Database-Query-Chatbot/
├── app.py                     # Main Flask application
├── requirements.txt           # Python dependencies
├── Backend/
│   ├── execute_query.py       # Query execution & AI integration
│   └── generate_prompt.py     # Schema analysis & prompt generation
├── Frontend/
│   └── chat.html              # Chat interface UI
├── Fine_Tuning/
│   ├── Instructions.txt       # AI instruction template
│   └── System_Prompt.txt      # Generated database context (auto-created)
├── Database_Credentials/
│   ├── .env                   # Environment variables (create this)
│   └── db_config.json         # Config cache (auto-created)
└── Results/                   # Query results output (auto-created)
```

---

## ⚙️ How It Works

```mermaid
graph LR
    A[User Question] --> B[Google Gemini AI]
    B --> C[MongoDB Query]
    C --> D[Query Execution]
    D --> E[Format Results]
    E --> F[Display in UI]
```

1. **Schema Analysis** — On startup, the system analyzes your MongoDB database structure
2. **Context Generation** — Creates a comprehensive system prompt with schema details
3. **Natural Language Processing** — Google Gemini AI interprets your questions
4. **Query Generation** — AI generates optimal MongoDB queries based on your schema
5. **Execution & Export** — Queries run securely with results available in multiple formats

---



### ⭐ Star this repository if you found it helpful!

**Made with ❤️ by Sujit Soni**

</div>
