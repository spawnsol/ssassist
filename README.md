# Spawn Personal Assistant

A production-grade AI-powered personal assistant for Miloš Milić, built with FastAPI, SQLAlchemy, and Telegram.

## Overview

The Spawn Personal Assistant is a comprehensive digital assistant that helps manage:

- **Tasks & Projects** - Create, organize, and track tasks with priority levels
- **Reminders** - Set recurring and one-time reminders with smart scheduling  
- **Notes** - Capture and search notes with full-text search and tagging
- **Contacts** - Manage relationships, birthdays, and important dates
- **Finance** - Track income, expenses, and get financial summaries
- **Documents** - Search and retrieve documents from Google Drive
- **Market Research** - Request and track research on business topics
- **Memory** - Build a persistent knowledge base about preferences and context
- **Voice Messages** - Process voice notes with automatic transcription

## Prerequisites

Before deploying, ensure you have:

1. **DigitalOcean Account** with:
   - Droplet (minimum 2GB RAM recommended)
   - Managed PostgreSQL with pgvector extension
   - Managed Redis instance
   - Spaces bucket for file storage

2. **Telegram Bot**:
   - Created via @BotFather
   - Bot token and webhook secret

3. **Google Workspace** (optional):
   - Service account with domain-wide delegation
   - Access to Google Drive API

4. **AI Services**:
   - Anthropic API key (for Claude)
   - OpenAI API key (for Whisper transcription)

## DigitalOcean Setup

### 1. Create Droplet

```bash
# Create Ubuntu 22.04 droplet with at least 2GB RAM
# Install Docker and Docker Compose
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh
sudo usermod -aG docker $USER

# Install Docker Compose
sudo curl -L "https://github.com/docker/compose/releases/download/v2.20.0/docker-compose-$(uname -s)-$(uname -m)" -o /usr/local/bin/docker-compose
sudo chmod +x /usr/local/bin/docker-compose
```

### 2. Create Managed PostgreSQL

- Go to DigitalOcean > Databases
- Create PostgreSQL 15 cluster with pgvector
- Note connection details for `.env`

### 3. Create Managed Redis

- Go to DigitalOcean > Databases  
- Create Redis cluster
- Note connection URL for `.env`

### 4. Create Spaces Bucket

- Go to DigitalOcean > Spaces
- Create bucket for audio storage
- Generate Spaces API keys

## Environment Variables

Copy `.env.example` to `.env` and configure:

```bash
# Core settings
LOG_LEVEL=INFO
AUTHORISED_USER_ID=811647055  # Miloš's Telegram ID

# Database
DATABASE_URL=postgresql+asyncpg://username:password@host:port/database
REDIS_URL=redis://username:password@host:port/database

# Telegram
TELEGRAM_BOT_TOKEN=your_bot_token_here
TELEGRAM_WEBHOOK_SECRET=your_webhook_secret_here
WEBHOOK_URL=https://assistant.spawnconsulting.com/webhook

# AI Services
ANTHROPIC_API_KEY=your_anthropic_key_here
OPENAI_API_KEY=your_openai_key_here

# AWS/DigitalOcean Spaces
AWS_ACCESS_KEY_ID=your_spaces_key_here
AWS_SECRET_ACCESS_KEY=your_spaces_secret_here
AWS_REGION=nyc3  # or your preferred region
AWS_S3_BUCKET=spawn-assistant-audio

# Google Workspace (optional)
GOOGLE_SERVICE_ACCOUNT_FILE=/app/google-service-account.json
GOOGLE_DOMAIN=spawnconsulting.com
GOOGLE_ADMIN_EMAIL=admin@spawnconsulting.com
```

## Google Workspace Setup

### 1. Create Service Account

```bash
# In Google Cloud Console:
1. Enable Google Drive API, Gmail API, Google Calendar API
2. Create service account
3. Download JSON key file
4. Enable domain-wide delegation
```

### 2. Configure Domain-Wide Delegation

In Google Admin Console:
1. Security > API Controls > Domain-wide Delegation
2. Add service account client ID
3. Authorize these OAuth scopes:
   ```
   https://www.googleapis.com/auth/drive.readonly
   https://www.googleapis.com/auth/gmail.readonly  
   https://www.googleapis.com/auth/calendar.readonly
   ```

## Deployment

### 1. Clone and Configure

```bash
git clone https://github.com/your-repo/spawn-assistant.git
cd spawn-assistant
cp .env.example .env
# Edit .env with your values
```

### 2. Deploy

```bash
chmod +x deploy.sh
./deploy.sh
```

The deployment script will:
- Pull latest code
- Build Docker images
- Start all services
- Run database migrations
- Seed memory profile
- Register Telegram webhook
- Verify health status

### 3. SSL Certificate

Install Let's Encrypt certificate:

```bash
# Install certbot
sudo snap install certbot --classic

# Get certificate
sudo certbot certonly --standalone -d assistant.spawnconsulting.com

# Restart nginx
docker-compose restart nginx
```

## First Run

After deployment:

1. **Test health check**:
   ```bash
   curl https://assistant.spawnconsulting.com/health
   ```

2. **Send test message** to the Telegram bot

3. **Verify status** with `/status` command

4. **Seed initial data**:
   ```bash
   docker-compose exec api python -m memory.seed
   ```

## Command Reference

### Telegram Commands

- `/start` - Initialize the assistant
- `/help` - Show available commands
- `/status` - System health check
- `/tasks` - List current tasks
- `/reminders` - List active reminders
- `/notes` - Search recent notes
- `/finance` - Monthly financial summary
- `/contacts` - List contacts
- `/briefing` - Generate daily briefing
- `/research <topic>` - Request market research
- `/docs <query>` - Search documents
- `/sync` - Force Google Drive sync
- `/goals` - View current goals
- `/reflect` - Weekly reflection prompt

### Natural Language

The assistant understands natural language for:

- **Task creation**: "Create task: Review quarterly report"
- **Note taking**: "Note: Meeting went well with client"  
- **Expense tracking**: "Spent 45 EUR on dinner"
- **Income logging**: "Earned 1200 EUR from consulting"
- **Reminders**: "Remind me to call John tomorrow at 2pm"
- **Questions**: "What tasks do I have?" "How much did I spend this month?"

### Docker Commands

```bash
# View logs
docker-compose logs -f api
docker-compose logs -f scheduler

# Restart services
docker-compose restart api
docker-compose restart scheduler

# Access container
docker-compose exec api bash

# Run migrations
docker-compose exec api alembic upgrade head

# Check service status
docker-compose ps
```

## Monitoring

### Health Checks

- **Application**: `https://assistant.spawnconsulting.com/health`
- **Database**: Checked automatically via health endpoint
- **Redis**: Checked automatically via health endpoint
- **Telegram**: Send `/status` command

### Logs

```bash
# Application logs
docker-compose logs -f api

# Scheduler logs  
docker-compose logs -f scheduler

# Nginx logs
docker-compose logs -f nginx

# All logs
docker-compose logs -f
```

### Key Metrics

Monitor these metrics:
- Response time for `/health` endpoint
- Telegram webhook success rate
- Database connection pool usage
- Redis memory usage
- Task/reminder processing delays

## Troubleshooting

### Common Issues

1. **Webhook not receiving messages**:
   ```bash
   # Check webhook status
   curl "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/getWebhookInfo"
   
   # Re-register webhook
   ./deploy.sh
   ```

2. **Database connection errors**:
   ```bash
   # Check database service
   docker-compose logs db
   
   # Test connection
   docker-compose exec api python -c "from db.session import engine; print('DB OK')"
   ```

3. **AI service errors**:
   - Verify API keys in `.env`
   - Check API quotas and billing
   - Review logs for specific error messages

### Debug Mode

Enable debug logging:

```bash
# In .env
LOG_LEVEL=DEBUG

# Restart services
docker-compose restart api scheduler
```

## Development

### Local Development

```bash
# Clone repo
git clone https://github.com/your-repo/spawn-assistant.git
cd spawn-assistant

# Create virtual environment
python3.11 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Set up local database
docker-compose up -d db redis

# Run migrations
alembic upgrade head

# Start development server
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### Testing

```bash
# Run tests
python -m pytest tests/

# Run specific test
python -m pytest tests/test_tasks.py

# With coverage
python -m pytest --cov=. tests/
```

### Adding New Tools

1. Create tool class in `tools/` directory
2. Implement `BaseTool` interface
3. Register in `tools/__init__.py`
4. Add intent handling in `bot/intent_detector.py`
5. Add formatting in `bot/formatter.py`
6. Test via natural language or direct API

## Architecture

### Service Architecture

```
Internet → Nginx → FastAPI → Tools → Database
                        ↓
                  Background Jobs
                        ↓
                  Scheduler/Workers
```

### Database Schema

- `tasks` - User tasks with priority and status
- `reminders` - Scheduled reminders with recurrence
- `notes` - User notes with full-text search
- `contacts` - Contact information and relationships
- `finance_entries` - Income/expense tracking
- `conversation_log` - Chat history for context
- `memory_entries` - Long-term user knowledge
- `documents` - Document metadata and embeddings

### Tool System

Tools are modular components that:
- Implement specific functionality (tasks, notes, etc.)
- Accept structured parameters
- Return structured results
- Handle database operations
- Support natural language interaction

## Security

### Access Control

- Single authorized user (Miloš's Telegram ID)
- Webhook signature verification
- Rate limiting via nginx
- SSL/TLS encryption

### Data Protection

- Environment variables for secrets
- No hardcoded credentials  
- Encrypted database connections
- Audit logging of all actions

### Network Security

- Only webhook and health endpoints exposed
- All other routes return 404
- Modern SSL configuration
- Security headers enabled

## Backup

### Database Backup

```bash
# Manual backup
docker-compose exec db pg_dump -U assistant_user assistant > backup.sql

# Automated backup (add to cron)
0 2 * * * docker-compose exec -T db pg_dump -U assistant_user assistant | gzip > /backups/assistant-$(date +\%Y\%m\%d).sql.gz
```

### File Backup

```bash
# Backup uploaded files
aws s3 sync s3://spawn-assistant-audio /local/backup/audio/

# Backup logs
docker-compose exec api tar czf - /app/logs | docker cp - ./logs-backup.tar.gz
```

## License

Copyright © 2024 Spawn Solutions. All rights reserved.

---

**Need help?** Contact the development team or check the troubleshooting section above.