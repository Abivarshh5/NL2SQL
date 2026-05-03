# NL2SQL - Natural Language to SQL Converter

NL2SQL is a sophisticated tool designed to bridge the gap between natural language and database queries. It allows users to interact with databases using plain English, automatically translating queries into optimized SQL commands.

## 🚀 Features

- **Natural Language Processing**: Translates complex English queries into accurate SQL.
- **Interactive Visualization**: Uses `react-force-graph` and `recharts` for data and relationship visualization.
- **Desktop Ready**: Built with Electron for a seamless desktop experience.
- **Modern UI**: Sleek, responsive interface powered by React and Tailwind CSS.
- **Database Schema Analysis**: Automatically understands and maps database schemas.
- **Export Options**: Export query results in various formats.

## 🛠️ Tech Stack

- **Frontend**: React 19, Vite, Tailwind CSS 4.0
- **Desktop**: Electron
- **Visualization**: Recharts, Framer Motion, Lucide React
- **Backend**: Python (Flask/FastAPI recommended for deployment)
- **Database**: Supports SQLite and other relational databases

## 📦 Installation

1. **Clone the repository**:
   ```bash
   git clone https://github.com/Abivarshh5/NL2SQL.git
   cd NL2SQL
   ```

2. **Install Frontend Dependencies**:
   ```bash
   npm install
   ```

3. **Install Backend Dependencies**:
   ```bash
   pip install -r backend/requirements.txt
   ```

## 🚀 Running the Application

### Development Mode

1. **Start the Vite development server**:
   ```bash
   npm run dev
   ```

2. **Launch Electron**:
   ```bash
   npm run electron-dev
   ```

3. **Start the Backend**:
   ```bash
   python backend/main.py
   ```

### Building for Production

```bash
npm run build
```

## 📂 Project Structure

- `frontend/`: React source code and components.
- `backend/`: Python logic for NLP and SQL generation.
- `electron/`: Main process and configuration for the desktop app.
- `data/`: Sample databases and datasets.
- `docs/`: Detailed documentation and architecture plans.

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.
