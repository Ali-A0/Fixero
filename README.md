# Fixero
 
**Fixero** is a service marketplace web app that connects clients with skilled workers — Electricians, Plumbers, Welders, Carpenters, and Home Cleaners. Clients browse workers, send job requests, and rate completed work. Workers manage requests, build a profile, and earn points and ratings. A built-in AI assistant (Groq / Llama 3.3) answers questions about the platform.
 
---
 
## Features
 
### For Clients
- Browse and filter workers by trade, sorted by rating
- Send job requests with a description and contact phone
- Cancel pending requests
- Mark jobs as completed and rate the worker (0–5) with a comment
- Dashboard with recommended workers and a top-workers leaderboard
 
### For Workers
- Profile with bio, trade, location, and profile photo
- Accept, decline, or complete incoming job requests
- Dashboard with completed jobs, points, and average rating
 
### Platform
- Role-based accounts (client / worker) with hashed passwords
- Automatic rating and points calculation from reviews
- AI chatbot (Fixero Assistant) with per-user conversation history
- Image upload for profile pictures (png, jpg, jpeg, gif)
- SQLite database, created automatically on first run
 
---
 
## Tech Stack
 
| Layer | Technology |
|-------|-----------|
| Backend | Python, Flask |
| Database | SQLite |
| AI | Groq API — `llama-3.3-70b-versatile` |
| Auth | Flask sessions, Werkzeug password hashing |
| Frontend | Jinja2 templates, HTML/CSS/JS |
 
---
 
## Getting Started
 
### Prerequisites
- Python 3.9+
- A [Groq API key](https://console.groq.com/)
 
### Installation
 
```bash
git clone https://github.com/<your-username>/fixero.git
cd fixero
 
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
 
pip install flask groq werkzeug
```
 
### Configuration
 
Open `app.py` and set:
 
```python
SECRET_KEY = "your-long-random-secret"
GROQ_API_KEY = "your-groq-api-key"
```
 
> **Security note:** never commit real keys. For production, load them from environment variables instead of hardcoding them.
 
### Run
 
```bash
python app.py
```
 
The app starts at **http://localhost:5000**. The database (`database.db`) and the uploads folder are created automatically on first run.
 
---
 
## Project Structure
 
```
fixero/
├── app.py                 # Flask app: routes, DB, chatbot
├── database.db            # SQLite DB (auto-generated)
├── templates/             # Jinja2 templates
│   ├── index.html
│   ├── signup.html
│   ├── login.html
│   ├── dashboard.html
│   ├── workers.html
│   ├── profile.html
│   ├── job_requests.html
│   ├── clients.html
│   └── chat.html
└── static/
    └── uploads/           # Worker profile images
```
 
---
 
## Routes
 
| Route | Method | Description | Access |
|-------|--------|-------------|--------|
| `/` | GET | Landing page | Public |
| `/signup` | GET, POST | Register as client or worker | Public |
| `/login` | GET, POST | Log in | Public |
| `/logout` | GET | Log out | Authenticated |
| `/dashboard` | GET | Role-based dashboard | Authenticated |
| `/workers` | GET | List workers (`?experience=` filter) | Public |
| `/profile` | GET, POST | View/edit profile | Authenticated |
| `/job_requests` | GET, POST | List / create job requests | Authenticated (create: client) |
| `/job_requests/<id>/status` | POST | Accept / decline / complete | Worker |
| `/job_requests/<id>/cancel` | POST | Cancel a request | Client |
| `/job_requests/<id>/complete` | POST | Complete and rate | Client |
| `/clients` | GET | List clients | Authenticated |
| `/chat` | GET | Chatbot page | Authenticated |
| `/get` | GET, POST | Chatbot reply (`msg` form field) | Authenticated |
| `/chat/reset` | POST | Clear chat history | Authenticated |
 
---
 
## Database Schema
 
- **users** — `id`, `name`, `email` (unique), `password` (hashed), `role` (`client` | `worker`), `location`
- **workers** — `id`, `user_id`, `experience`, `bio`, `rating`, `points`, `profile_img`
- **job_requests** — `id`, `client_id`, `worker_id`, `description`, `contact_phone`, `status`, `created_at`
- **reviews** — `id`, `client_id`, `worker_id`, `rating` (0–5), `comment`, `created_at`
 
**Job status flow:** `pending` → `accepted` / `declined` / `cancelled` → `completed`
 
**Ranking logic:** a worker's `points` is the sum of all review ratings; `rating` is the average.
 
---
 
## AI Assistant
 
The chatbot is scoped to Fixero topics (hiring workers, job requests, profiles, ratings, home services) and keeps replies short. Conversation history is stored in memory per user and can be cleared via `/chat/reset`.
 
---
 
## Screenshots
 
<!-- Add screenshots here, e.g. -->
<!-- ![Dashboard](docs/dashboard.png) -->
 
---
 
## Roadmap
 
- Move secrets to environment variables
- Add CSRF protection to forms
- Persist chat history in the database
- Worker availability and service areas
- Email / in-app notifications
 
---
 
## License
 
This project is for educational purposes. Add a license of your choice (e.g. MIT) before public distribution.
 
