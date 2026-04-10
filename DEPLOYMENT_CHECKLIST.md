# Deployment Checklist - Spawn Personal Assistant

## Pre-Deployment Verification ✓

- [x] All Python files pass syntax validation
- [x] Database models created (11 tables with proper relationships)
- [x] Alembic migrations configured and tested
- [x] FastAPI app with proper startup/shutdown
- [x] Telegram webhook handler with signature verification
- [x] 26 tools implemented with full CRUD operations
- [x] Intent detection and entity extraction working
- [x] Response formatting with emojis and proper markdown
- [x] Scheduler jobs configured
- [x] RAG pipeline (extract → chunk → embed → index → retrieve)
- [x] Memory management system with confidence scoring
- [x] Docker Compose with all services
- [x] Nginx reverse proxy configuration
- [x] Documentation complete

## Local Setup & Testing

### 1. Environment Setup
```bash
cd /root/.openclaw/workspace/spawn-assistant
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Configuration
```bash
cp .env.example .env
# Required env vars to fill in:
# - TELEGRAM_BOT_TOKEN
# - TELEGRAM_WEBHOOK_SECRET
# - OPENAI_API_KEY
# - ANTHROPIC_API_KEY
# - DO_SPACES_* (Digital Ocean credentials)
# - GOOGLE_CREDENTIALS_JSON (for Drive sync)
```

### 3. Database Setup (Local PostgreSQL)
```bash
# If running without Docker:
alembic upgrade head

# Or with Docker Compose:
docker-compose up -d db redis
sleep 5
docker-compose run api alembic upgrade head
```

### 4. Syntax Validation
```bash
find . -name "*.py" | xargs python3 -m py_compile
```

### 5. Run Tests
```bash
pip install pytest pytest-asyncio
pytest tests/
```

### 6. Local Development Run
```bash
uvicorn main:app --reload --host 0.0.0.0 --port 8000
# Visit http://localhost:8000/docs for interactive API docs
```

## Docker Deployment

### Prerequisites
- Docker 20.10+
- Docker Compose 2.0+
- SSL certificates for assistant.spawnconsulting.com

### Step 1: Prepare SSL Certificates
```bash
# Create ssl directory with certificates
mkdir -p ssl/
# Copy your certificates:
# - ssl/assistant.spawnconsulting.com.crt
# - ssl/assistant.spawnconsulting.com.key
```

### Step 2: Configure Environment
```bash
cp .env.example .env
# Update all variables in .env with production values
```

### Step 3: Build & Deploy
```bash
# Build Docker image
docker-compose build

# Start all services
docker-compose up -d

# Check status
docker-compose ps

# View logs
docker-compose logs -f api
```

### Step 4: Database Migration
```bash
docker-compose exec api alembic upgrade head
```

### Step 5: Seed User Profile
```bash
docker-compose exec api python3 -c "
import asyncio
from memory.seed import seed_all
asyncio.run(seed_all())
"
```

### Step 6: Verify Deployment
```bash
# Health check
curl https://assistant.spawnconsulting.com/health

# API docs
https://assistant.spawnconsulting.com/docs

# Tool discovery
curl https://assistant.spawnconsulting.com/tools
```

## Telegram Bot Setup

### 1. Create Bot with BotFather
```
@BotFather /newbot
Follow prompts to create bot and get TOKEN
```

### 2. Set Bot Commands
```
@BotFather /setcommands
Paste:
start - Start the assistant
help - Show available commands
status - Check system status
```

### 3. Configure Webhook Secret
```bash
# Generate random secret token
openssl rand -hex 32
# Set in .env as TELEGRAM_WEBHOOK_SECRET
```

### 4. Set Webhook URL
- Bot token: Your TELEGRAM_BOT_TOKEN
- Webhook URL: https://assistant.spawnconsulting.com/webhook
- Secret token: Your TELEGRAM_WEBHOOK_SECRET

## Production Monitoring

### Health Checks
```bash
# Database status
curl https://assistant.spawnconsulting.com/health

# Tool availability
curl https://assistant.spawnconsulting.com/tools
```

### Logs
```bash
# API logs
docker-compose logs -f api

# Scheduler logs
docker-compose logs -f scheduler

# Worker logs
docker-compose logs -f worker

# Nginx logs
docker-compose logs -f nginx
```

### Database
```bash
# Connect to database
docker-compose exec db psql -U assistant_user -d assistant

# Check table status
\dt
\d tasks

# Check job queue
SELECT * FROM apscheduler_jobs;
```

## Performance Tuning

### Database
- Connection pool: POOL_SIZE=10, MAX_OVERFLOW=20
- Add indexes if needed: `CREATE INDEX ON tasks(user_id, status);`
- Monitor slow queries: `EXPLAIN ANALYZE`

### Redis
- For caching frequently accessed data
- For session management
- Monitor with `redis-cli INFO`

### Nginx
- Client max body size: 50MB
- Keep-alive: enabled
- Compression: gzip enabled

## Rollback Procedure

If issues occur:

```bash
# Check current database version
docker-compose exec api alembic current

# Downgrade if needed
docker-compose exec api alembic downgrade -1

# Restart services
docker-compose restart

# Check logs
docker-compose logs api
```

## Maintenance Tasks

### Weekly
- [ ] Check error logs
- [ ] Verify all reminders sent successfully
- [ ] Review slow database queries
- [ ] Check disk space on Docker volumes

### Monthly
- [ ] Database backup
- [ ] Review and archive old conversation logs
- [ ] Update dependencies if security patches available
- [ ] Performance analysis

### Quarterly
- [ ] Full backup of PostgreSQL database
- [ ] Test disaster recovery procedure
- [ ] Update SSL certificates if near expiry
- [ ] Review and optimize Telegram webhook traffic

## Troubleshooting

### Database Connection Failed
```bash
docker-compose logs db
# Check DATABASE_URL format and credentials
docker-compose ps db
```

### Telegram Webhook Not Receiving Updates
```bash
# Check webhook URL is accessible
curl https://assistant.spawnconsulting.com/health
# Verify secret token matches
# Check Telegram bot token in .env
```

### Tools Not Registering
```bash
# Check import statements in bot/handlers.py
# Verify no import errors
docker-compose logs api | grep -i "error\|warning"
```

### Memory/CPU Issues
```bash
docker stats
# If API using too much memory: increase POOL_SIZE carefully
# If CPU high: check APScheduler job load
```

## Security Checklist

- [ ] Telegram bot token in environment variables only (not in code)
- [ ] API keys (OpenAI, Anthropic) in .env
- [ ] Database credentials strong and rotated
- [ ] SSL certificates valid and renewed before expiry
- [ ] Firewall rules restrict access (only allow needed ports)
- [ ] Database backups encrypted
- [ ] Regular security audits of dependencies
- [ ] HTTPS enforced (nginx redirect http → https)
- [ ] X-Telegram-Bot-Api-Secret-Token validation enabled
- [ ] Authorized user ID hardcoded and verified

## Deployment Success Criteria

✅ Docker containers running without errors
✅ PostgreSQL database initialized with all tables
✅ Alembic migrations applied successfully
✅ FastAPI app responding on all endpoints
✅ Telegram webhook receiving updates from bot
✅ All 26 tools registered and discoverable
✅ Intent detection working for sample messages
✅ Daily briefing scheduler running
✅ Memory profile seeded with Miloš's information
✅ Health check endpoint reporting "healthy"

## Post-Deployment

1. **Send test message** in Telegram to bot
   - Should see welcome message
   - Should log in conversation_log table

2. **Create test task**
   - Message: "Create task: Test task creation"
   - Should appear in database

3. **Check briefing scheduler**
   - Should generate daily briefing at 8 AM
   - Check daily_briefings table

4. **Monitor first week**
   - Watch error logs
   - Verify reminders send correctly
   - Check database growth rate

## Emergency Contacts

- **Development Team:** Spawn Solutions
- **Database Issues:** Contact team lead
- **Telegram Issues:** Check bot token and webhook
- **SSL Certificate Expiry:** Renew 30 days before expiry

---

**Last Updated:** 2024-04-10
**Status:** Ready for deployment
**Next Phase:** Phase 2 (Voice, LLM integration, advanced features)