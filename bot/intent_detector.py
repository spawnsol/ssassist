import re
import os
import logging
from typing import Dict, List, Optional, Tuple
from enum import Enum

import anthropic

logger = logging.getLogger(__name__)


class Intent(Enum):
    """User intent types."""
    SET_REMINDER = "set_reminder"
    ADD_TASK = "add_task"
    ADD_NOTE = "add_note"
    LOG_FINANCE = "log_finance"
    REQUEST_RESEARCH = "request_research"
    REQUEST_NEWS = "request_news"
    DOCUMENT_QUERY = "document_query"
    ASK_QUESTION = "ask_question"
    UPDATE_STATUS = "update_status"
    PERSONAL = "personal"
    
    # Legacy support for existing patterns
    CREATE_TASK = "add_task"
    LIST_TASKS = "list_tasks"
    COMPLETE_TASK = "complete_task"
    CREATE_REMINDER = "set_reminder"
    LIST_REMINDERS = "list_reminders"
    CREATE_NOTE = "add_note"
    SEARCH_NOTES = "search_notes"
    ADD_EXPENSE = "log_finance"
    ADD_INCOME = "log_finance"
    GET_FINANCE_SUMMARY = "get_finance_summary"
    ADD_CONTACT = "add_contact"
    SEARCH_CONTACTS = "search_contacts"
    GET_BIRTHDAYS = "get_birthdays"
    QUERY_DOCUMENTS = "document_query"
    RESEARCH_REQUEST = "request_research"
    SAVE_MEMORY = "save_memory"
    GET_HELP = "get_help"
    GET_STATUS = "get_status"
    GENERAL_CHAT = "general_chat"


class IntentDetector:
    """Detects user intent from message text using Claude with pattern fallback."""
    
    def __init__(self):
        # Initialize Claude client
        self.claude_client = anthropic.AsyncAnthropic(
            api_key=os.getenv("ANTHROPIC_API_KEY")
        )
        
        self.patterns = {
            Intent.CREATE_TASK: [
                r"create.{0,20}task",
                r"add.{0,20}task",
                r"new.{0,20}task",
                r"remind me to",
                r"i need to",
                r"todo:",
                r"task:"
            ],
            Intent.LIST_TASKS: [
                r"list.{0,20}tasks",
                r"show.{0,20}tasks",
                r"my tasks",
                r"what.{0,20}tasks",
                r"pending tasks"
            ],
            Intent.COMPLETE_TASK: [
                r"complete.{0,20}task",
                r"finish.{0,20}task",
                r"done with",
                r"mark.{0,20}complete",
                r"task.{0,20}done"
            ],
            Intent.CREATE_REMINDER: [
                r"remind me",
                r"set.{0,20}reminder",
                r"create.{0,20}reminder",
                r"alert me",
                r"notification"
            ],
            Intent.LIST_REMINDERS: [
                r"list.{0,20}reminders",
                r"show.{0,20}reminders",
                r"my reminders",
                r"upcoming reminders"
            ],
            Intent.CREATE_NOTE: [
                r"take.{0,20}note",
                r"note:",
                r"remember.{0,20}this",
                r"write.{0,20}down",
                r"save.{0,20}note"
            ],
            Intent.SEARCH_NOTES: [
                r"find.{0,20}note",
                r"search.{0,20}notes",
                r"look.{0,20}for",
                r"what.{0,20}did.{0,20}i.{0,20}note"
            ],
            Intent.ADD_EXPENSE: [
                r"spent",
                r"expense",
                r"paid",
                r"bought",
                r"cost",
                r"charged"
            ],
            Intent.ADD_INCOME: [
                r"earned",
                r"income",
                r"received",
                r"got paid",
                r"salary",
                r"revenue"
            ],
            Intent.GET_FINANCE_SUMMARY: [
                r"finance.{0,20}summary",
                r"money.{0,20}summary",
                r"spending",
                r"budget",
                r"financial.{0,20}overview"
            ],
            Intent.ADD_CONTACT: [
                r"add.{0,20}contact",
                r"new.{0,20}contact",
                r"save.{0,20}contact",
                r"remember.{0,20}person"
            ],
            Intent.SEARCH_CONTACTS: [
                r"find.{0,20}contact",
                r"search.{0,20}contacts",
                r"who.{0,20}is",
                r"contact.{0,20}info"
            ],
            Intent.GET_BIRTHDAYS: [
                r"birthday",
                r"birthdays",
                r"who.{0,20}birthday",
                r"upcoming.{0,20}birthdays"
            ],
            Intent.QUERY_DOCUMENTS: [
                r"search.{0,20}documents",
                r"find.{0,20}document",
                r"look.{0,20}in.{0,20}files",
                r"document.{0,20}search"
            ],
            Intent.RESEARCH_REQUEST: [
                r"research",
                r"look.{0,20}up",
                r"find.{0,20}information",
                r"tell.{0,20}me.{0,20}about",
                r"market.{0,20}research"
            ],
            Intent.GET_HELP: [
                r"help",
                r"what.{0,20}can.{0,20}you",
                r"how.{0,20}to",
                r"commands"
            ],
            Intent.GET_STATUS: [
                r"status",
                r"health",
                r"how.{0,20}are.{0,20}you",
                r"system.{0,20}status"
            ]
        }
    
    async def detect_intent_async(self, text: str) -> Optional[Tuple[Intent, float, Dict]]:
        """
        Async Claude-powered intent detection.
        Returns (intent, confidence_score, entities) or None if failed.
        """
        # Try Claude-powered detection first
        try:
            claude_result = await self._detect_with_claude(text)
            if claude_result:
                return claude_result
        except Exception as e:
            logger.warning(f"Claude intent detection failed: {e}")
        
        return None
    
    async def detect_intent(self, text: str) -> Tuple[Intent, float]:
        """
        Detect intent from message text using Claude with pattern fallback.
        Returns (intent, confidence_score).
        """
        # Try Claude-powered detection first
        try:
            claude_result = await self._detect_with_claude(text)
            if claude_result:
                intent, confidence, entities = claude_result
                return intent, confidence
        except Exception as e:
            logger.warning(f"Claude intent detection failed: {e}")
        
        # Fallback to pattern matching
        return self._detect_with_patterns(text)
    
    def detect_intent(self, text: str) -> Tuple[Intent, float]:
        """
        Synchronous wrapper for backward compatibility.
        """
        return self._detect_with_patterns(text)
    
    def _detect_with_patterns(self, text: str) -> Tuple[Intent, float]:
        """
        Pattern-based intent detection for speed and reliability.
        """
        text_lower = text.lower()
        
        # Check for command patterns
        for intent, patterns in self.patterns.items():
            for pattern in patterns:
                if re.search(pattern, text_lower):
                    confidence = 0.8  # Base confidence for pattern match
                    
                    # Boost confidence for exact matches
                    if pattern.replace(r".{0,20}", " ") in text_lower:
                        confidence = 0.9
                    
                    return intent, confidence
        
        # Check for monetary amounts (finance intents)
        money_pattern = r"[\$€₹]?\d+(?:\.\d{2})?[\s]*(?:eur|usd|rsd|dollars?|euros?|dinars?)?"
        if re.search(money_pattern, text_lower):
            # Determine if it's income or expense
            income_words = ["earned", "received", "got", "income", "salary", "revenue"]
            expense_words = ["spent", "paid", "bought", "cost", "expense"]
            
            if any(word in text_lower for word in income_words):
                return Intent.ADD_INCOME, 0.7
            elif any(word in text_lower for word in expense_words):
                return Intent.ADD_EXPENSE, 0.7
        
        # Default to general chat
        return Intent.GENERAL_CHAT, 0.5
    
    async def _detect_with_claude(self, text: str) -> Optional[Tuple[Intent, float, Dict]]:
        """
        Use Claude to detect intent and extract entities.
        """
        prompt = f"""Analyze this user message and extract intent and entities.

Message: "{text}"

Available intents:
- SET_REMINDER: User wants to be reminded of something at a specific time
- ADD_TASK: User wants to create a task or todo item
- ADD_NOTE: User wants to save a note or remember something
- LOG_FINANCE: User mentions spending money, earning income, or financial transactions
- REQUEST_RESEARCH: User asks for research on a topic
- REQUEST_NEWS: User wants market news or updates
- DOCUMENT_QUERY: User wants to search through documents
- ASK_QUESTION: User has a general question
- UPDATE_STATUS: User wants to update their status
- PERSONAL: Personal conversation/chat

Return JSON format:
{{
  "intent": "intent_name",
  "confidence": 0.85,
  "entities": {{
    "amount": "45.50",
    "currency": "EUR", 
    "title": "Meeting with client",
    "date": "tomorrow at 3pm",
    "description": "Lunch with team"
  }}
}}

Extract relevant entities based on intent:
- For SET_REMINDER: message, time/date
- For ADD_TASK: title, description, priority ("urgent"->1, "important"->2, normal->3), project, due_date
- For ADD_NOTE: content, tags, project
- For LOG_FINANCE: amount, currency, description, type (income/expense)

Respond only with valid JSON."""

        try:
            response = await self.claude_client.messages.create(
                model="claude-3-haiku-20240307",
                max_tokens=500,
                messages=[{"role": "user", "content": prompt}]
            )
            
            import json
            result = json.loads(response.content[0].text.strip())
            
            # Map intent string to enum
            intent_str = result.get("intent")
            try:
                intent = Intent(intent_str.lower())
            except ValueError:
                return None
                
            confidence = result.get("confidence", 0.5)
            entities = result.get("entities", {})
            
            return intent, confidence, entities
            
        except Exception as e:
            logger.warning(f"Claude parsing error: {e}")
            return None
    
    def extract_entities(self, text: str, intent: Intent) -> Dict[str, str]:
        """Extract entities from text based on intent."""
        entities = {}
        text_lower = text.lower()
        
        if intent in [Intent.ADD_EXPENSE, Intent.ADD_INCOME]:
            # Extract amount
            money_match = re.search(r"([\$€₹]?\d+(?:\.\d{2})?)", text)
            if money_match:
                entities["amount"] = money_match.group(1).replace("$", "").replace("€", "").replace("₹", "")
            
            # Extract currency
            currency_match = re.search(r"\b(eur|usd|rsd|dollars?|euros?|dinars?)\b", text_lower)
            if currency_match:
                currency_map = {
                    "dollars": "USD", "dollar": "USD", "usd": "USD",
                    "euros": "EUR", "euro": "EUR", "eur": "EUR",
                    "dinars": "RSD", "dinar": "RSD", "rsd": "RSD"
                }
                entities["currency"] = currency_map.get(currency_match.group(1), "EUR")
            
            # Extract description (remove amount and currency)
            description = text
            if money_match:
                description = description.replace(money_match.group(1), "").strip()
            if currency_match:
                description = re.sub(currency_match.group(1), "", description, flags=re.IGNORECASE).strip()
            
            entities["description"] = description
        
        elif intent == Intent.CREATE_TASK:
            # Extract task title (usually everything after trigger words)
            task_patterns = ["create task", "add task", "new task", "remind me to", "i need to", "todo:", "task:"]
            for pattern in task_patterns:
                if pattern in text_lower:
                    title = text[text_lower.find(pattern) + len(pattern):].strip()
                    if title:
                        entities["title"] = title
                        break
        
        elif intent == Intent.CREATE_NOTE:
            # Extract note content
            note_patterns = ["note:", "remember this:", "take note:", "write down:"]
            for pattern in note_patterns:
                if pattern in text_lower:
                    content = text[text_lower.find(pattern) + len(pattern):].strip()
                    if content:
                        entities["content"] = content
                        break
            
            if "content" not in entities:
                # If no specific pattern, use the whole message
                entities["content"] = text
        
        return entities