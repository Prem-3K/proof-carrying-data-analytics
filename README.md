🛡️ Proof-Carrying Data Analyst

A verification-first data analysis system that allows users to upload CSV/XLSX datasets, ask natural-language questions about the data, and receive answers only when the result can be independently verified.

The system follows a Understand → Plan → Act → Verify → Decide workflow. Instead of simply generating an answer, it executes the planned analysis and independently recomputes the result using a separate verification method.

🚀 What the Project Does

Proof-Carrying Data Analyst is a Streamlit-based data analysis application designed to reduce incorrect or unsupported answers when working with structured datasets.

Users can:

Upload CSV and XLSX datasets

View dataset structure and data-quality information

Ask questions using natural-language-style queries

Search using column names and values from the uploaded data

Handle minor spelling variations and fuzzy matches

Perform lookups, filtering, counting, totals, averages, minimums and maximums

Group results by a column

Detect missing or unreliable information

Identify data-quality problems

View the reasoning steps used to produce an answer

See the generated analysis code

Independently verify the result before it is displayed

The system does not silently guess when information cannot be reliably determined.

Possible outcomes include:

VERIFIED

DATA NOT FOUND IN THE PROVIDED DOCUMENT

CANNOT RELIABLY DETERMINE FROM THE PROVIDED DATA

🧠 How It Works

For every user question, the system follows five stages:

Understand
    ↓
Plan
    ↓
Act
    ↓
Verify
    ↓
Decide

1. Understand

The system identifies relevant columns and values from the uploaded dataset.

It is designed to work with the schema of the uploaded data rather than relying on a fixed dataset structure.

2. Plan

The system determines the required operation, such as:

Lookup

Filter

Count

Sum

Average

Minimum

Maximum

Grouping

Distinct values

3. Act

The system generates Pandas-based analysis code from predefined templates and executes it against the dataset.

4. Verify

The result is independently recomputed using plain Python loops rather than relying only on the Pandas execution.

The two results are compared.

5. Decide

The system only returns a VERIFIED result when the independent verification agrees with the executed analysis.

If the information is missing or unreliable, the system withholds the answer instead of guessing.

🛠️ Technologies Used

Programming Language

Python 3

User Interface

Streamlit

Data Processing

Pandas

OpenPyXL

File Formats

CSV

XLSX

XLSM

Testing

Python unittest

Optional pytest

AI / Reasoning Approach

This project uses a deterministic, rule-based analysis engine rather than an external LLM API.

No OpenAI API key or other AI API key is required.

The system performs schema-aware query interpretation, fuzzy matching, template-based code generation and independent verification.

This makes the demonstrated results reproducible.

📁 Project Structure

proof-carrying-data-analyst/
│
├── .streamlit/
│   └── config.toml
│
├── pcda/
│   ├── __init__.py
│   ├── agent.py
│   ├── engine.py
│   ├── loader.py
│   ├── parser.py
│   ├── starters.py
│   ├── text.py
│   └── theme.py
│
├── sample_data/
│   ├── billing_sept.csv
│   ├── sales_messy.csv
│   └── sales_sept.csv
│
├── tests/
│   ├── smoke_ui.py
│   └── test_engine.py
│
├── app.py
├── requirements.txt
├── run.sh
├── .gitignore
└── README.md

⚙️ Installation

Requirements

Install:

Python 3.10 or newer

Git

Python 3.12 is recommended.

Check your Python installation:

python --version

Check Git:

git --version

1. Clone the repository

git clone https://github.com/Prem-3K/proof-carrying-data-analytics.git

Enter the project directory:

cd proof-carrying-data-analyst

2. Create a virtual environment

Windows

python -m venv .venv

Activate it:

.venv\Scripts\activate

Linux/macOS

python3 -m venv .venv
source .venv/bin/activate

3. Install dependencies

pip install -r requirements.txt

The required Python packages are:

streamlit
pandas
openpyxl

▶️ Running the Application

From the project root:

streamlit run app.py

Streamlit will display a local address, normally:

http://localhost:8501

Open that address in a web browser.

📊 Using the Application

Option 1 — Use the included sample data

Start the application.

Open the sidebar.

Click:

Load sample datasets

The application will load the included sample CSV files.

Option 2 — Upload your own data

Click the file uploader and upload:

.csv
.xlsx
.xlsm

files.

The system will analyze the uploaded datasets and generate a dataset overview.

🔎 Example Questions

After loading the sample datasets, example queries can include questions such as:

What is the total sales?

What is the average sales?

Show the sales for Notebook in North.

How many records are there?

What products are available?

The exact questions available depend on the columns and values contained in the uploaded dataset.

🧪 Running the Tests

From the project root:

python -m unittest discover -s tests -v

The test suite checks the analysis engine and core behaviour.

If pytest is installed, the tests can also be run using:

pytest

🔁 Reproducing the Demonstrated Result

To reproduce the demonstrated workflow:

Step 1

Clone the repository:

git clone https://github.com/Prem-3K/proof-carrying-data-analytics.git
cd proof-carrying-data-analyst

Step 2

Create and activate the virtual environment:

python -m venv .venv

Windows:

.venv\Scripts\activate

Step 3

Install dependencies:

pip install -r requirements.txt

Step 4

Start the application:

streamlit run app.py

Step 5

Open:

http://localhost:8501

Step 6

In the sidebar, select:

Load sample datasets

Step 7

Ask a question using the search box.

Step 8

Inspect the result.

The application displays:

The answer

Verification status

Matching records

Analysis/reasoning steps

Generated analysis code

Independent verification information

A result is displayed as VERIFIED only when the executed analysis and independent verification agree.

🔐 Reproducibility and Reliability

The application is designed so that the demonstrated results can be reproduced from the repository.

The repository contains:

Source code

Dependency list

Sample datasets

Test suite

Configuration

Run instructions

No external API key is required.

The same sample datasets and query should produce the same deterministic result.

⚠️ Known Limitations

The current analysis engine supports operations including:

Lookups

Filters

Date filtering

Total

Average

Count

Minimum

Maximum

Grouping

Distinct values

It does not currently support complex multi-step questions, arbitrary joins between datasets, or every possible natural-language comparison.

When a question cannot be reliably answered from the available data, the system is designed to avoid inventing an answer.

👥 Project

Proof-Carrying Data Analyst

Built as a data-analysis and verification-focused project.

📜 License

This project is intended for educational and demonstration purposes.