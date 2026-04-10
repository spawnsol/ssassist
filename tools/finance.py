from typing import Dict, Any, List, Optional
from datetime import date, datetime, timedelta
from decimal import Decimal
import re
import aiohttp
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, func, desc

from .base import BaseTool, ToolResult, UserContext
from .registry import register_tool
from db.models import Finance


class FinanceCategoryDetector:
    """Detects categories from natural language descriptions."""
    
    CATEGORY_PATTERNS = {
        "salary": ["salary", "wage", "payroll", "income from work", "monthly pay"],
        "freelance": ["freelance", "consulting", "contract", "project payment", "client payment"],
        "infrastructure": ["aws", "azure", "google cloud", "hosting", "server", "domain", "saas"],
        "travel": ["flight", "hotel", "taxi", "uber", "fuel", "gas", "parking", "train", "bus"],
        "marketing": ["ads", "advertising", "facebook ads", "google ads", "marketing", "promotion"],
        "food": ["lunch", "dinner", "breakfast", "restaurant", "coffee", "groceries", "food"],
        "office": ["office", "rent", "utilities", "electricity", "internet", "phone", "supplies"],
        "equipment": ["laptop", "computer", "phone", "tablet", "software", "license", "equipment"],
        "legal": ["lawyer", "legal", "court", "attorney", "notary", "legal fees"],
        "health": ["doctor", "medicine", "pharmacy", "hospital", "dentist", "health"],
        "entertainment": ["movie", "concert", "entertainment", "netflix", "spotify", "games"]
    }
    
    @classmethod
    def detect_category(cls, description: str) -> Optional[str]:
        """Detect category from description text."""
        desc_lower = description.lower()
        
        for category, patterns in cls.CATEGORY_PATTERNS.items():
            for pattern in patterns:
                if pattern in desc_lower:
                    return category
        
        return None


class CurrencyConverter:
    """Handles currency conversion using ECB rates."""
    
    @staticmethod
    async def get_eur_rate(from_currency: str) -> Optional[float]:
        """Get EUR conversion rate from ECB API."""
        if from_currency.upper() == "EUR":
            return 1.0
            
        try:
            async with aiohttp.ClientSession() as session:
                url = f"https://api.frankfurter.app/latest?from={from_currency.upper()}&to=EUR"
                async with session.get(url) as response:
                    if response.status == 200:
                        data = await response.json()
                        return data.get("rates", {}).get("EUR")
            return None
        except Exception:
            return None
    
    @staticmethod
    async def convert_to_eur(amount: Decimal, currency: str) -> Optional[Decimal]:
        """Convert amount to EUR."""
        rate = await CurrencyConverter.get_eur_rate(currency)
        if rate:
            return amount * Decimal(str(rate))
        return None


@register_tool
class AddFinanceTool(BaseTool):
    """Tool to add a financial transaction."""
    
    @property
    def name(self) -> str:
        return "add_finance"
    
    @property
    def description(self) -> str:
        return "Add a financial transaction (income, expense, investment)"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "type": {"type": "string", "description": "Transaction type (income, expense, investment)"},
            "amount": {"type": "number", "description": "Transaction amount"},
            "currency": {"type": "string", "description": "Currency code (EUR, USD, RSD)"},
            "description": {"type": "string", "description": "Transaction description"},
            "category": {"type": "string", "description": "Transaction category", "required": False},
            "project": {"type": "string", "description": "Project name", "required": False},
            "counterparty": {"type": "string", "description": "Counterparty name", "required": False},
            "date": {"type": "string", "description": "Transaction date (YYYY-MM-DD)", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["type", "amount", "currency", "description"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        # Validate transaction type
        valid_types = ["income", "expense", "investment", "transfer"]
        if parameters["type"] not in valid_types:
            return ToolResult.error(f"Invalid type. Must be one of: {', '.join(valid_types)}")
        
        # Parse date
        transaction_date = date.today()
        if date_str := parameters.get("date"):
            try:
                transaction_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            except ValueError:
                return ToolResult.error("Invalid date format. Use YYYY-MM-DD.")
        
        # Detect category if not provided
        category = parameters.get("category")
        if not category:
            category = FinanceCategoryDetector.detect_category(parameters["description"])
        
        # Convert to EUR for consistent tracking
        amount = Decimal(str(parameters["amount"]))
        currency = parameters["currency"].upper()
        eur_amount = None
        
        if currency != "EUR":
            eur_amount = await CurrencyConverter.convert_to_eur(amount, currency)
        
        finance = Finance(
            user_id=context.user_id,
            type=parameters["type"],
            amount=amount,
            currency=currency,
            eur_amount=eur_amount,
            description=parameters["description"],
            category=category,
            project=parameters.get("project"),
            counterparty=parameters.get("counterparty"),
            date=transaction_date
        )
        
        db_session.add(finance)
        await db_session.commit()
        
        return ToolResult.success(
            f"Added {finance.type}: {finance.amount} {finance.currency}",
            data={
                "transaction_id": str(finance.id),
                "type": finance.type,
                "amount": str(finance.amount),
                "currency": finance.currency,
                "description": finance.description
            }
        )


@register_tool
class GetFinanceSummaryTool(BaseTool):
    """Tool to get financial summary."""
    
    @property
    def name(self) -> str:
        return "get_finance_summary"
    
    @property
    def description(self) -> str:
        return "Get financial summary by period and currency"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "period": {"type": "string", "description": "Period (week, month, quarter, year)", "required": False},
            "currency": {"type": "string", "description": "Currency filter", "required": False},
            "project": {"type": "string", "description": "Project filter", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        # Calculate date range
        period = parameters.get("period", "month")
        today = date.today()
        
        if period == "week":
            start_date = today - timedelta(days=7)
        elif period == "month":
            start_date = today.replace(day=1)
        elif period == "quarter":
            quarter_start = ((today.month - 1) // 3) * 3 + 1
            start_date = today.replace(month=quarter_start, day=1)
        elif period == "year":
            start_date = today.replace(month=1, day=1)
        else:
            start_date = today - timedelta(days=30)
        
        query = select(Finance).where(
            and_(
                Finance.user_id == context.user_id,
                Finance.date >= start_date
            )
        )
        
        if currency := parameters.get("currency"):
            query = query.where(Finance.currency == currency.upper())
        
        if project := parameters.get("project"):
            query = query.where(Finance.project == project)
        
        result = await db_session.execute(query)
        transactions = result.scalars().all()
        
        # Calculate summary by type and currency
        summary = {}
        for transaction in transactions:
            currency = transaction.currency
            if currency not in summary:
                summary[currency] = {"income": 0, "expense": 0, "investment": 0}
            
            summary[currency][transaction.type] += float(transaction.amount)
        
        # Calculate net for each currency
        for currency_data in summary.values():
            currency_data["net"] = currency_data["income"] - currency_data["expense"]
        
        return ToolResult.success(
            f"Financial summary for {period}",
            data={
                "period": period,
                "start_date": start_date.isoformat(),
                "end_date": today.isoformat(),
                "summary": summary,
                "transaction_count": len(transactions)
            }
        )


@register_tool
class ListTransactionsTool(BaseTool):
    """Tool to list recent transactions."""
    
    @property
    def name(self) -> str:
        return "list_transactions"
    
    @property
    def description(self) -> str:
        return "List recent financial transactions with filters"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "type": {"type": "string", "description": "Filter by type", "required": False},
            "currency": {"type": "string", "description": "Filter by currency", "required": False},
            "category": {"type": "string", "description": "Filter by category", "required": False},
            "project": {"type": "string", "description": "Filter by project", "required": False},
            "days": {"type": "integer", "description": "Days back to look", "required": False},
            "limit": {"type": "integer", "description": "Maximum number of transactions", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        query = select(Finance).where(Finance.user_id == context.user_id)
        
        # Date filter
        days_back = parameters.get("days", 30)
        start_date = date.today() - timedelta(days=days_back)
        query = query.where(Finance.date >= start_date)
        
        # Other filters
        if transaction_type := parameters.get("type"):
            query = query.where(Finance.type == transaction_type)
        
        if currency := parameters.get("currency"):
            query = query.where(Finance.currency == currency.upper())
        
        if category := parameters.get("category"):
            query = query.where(Finance.category == category)
        
        if project := parameters.get("project"):
            query = query.where(Finance.project == project)
        
        query = query.order_by(desc(Finance.date), desc(Finance.created_at))
        
        if limit := parameters.get("limit", 20):
            query = query.limit(limit)
        
        result = await db_session.execute(query)
        transactions = result.scalars().all()
        
        transaction_list = []
        for transaction in transactions:
            transaction_data = {
                "id": str(transaction.id),
                "type": transaction.type,
                "amount": str(transaction.amount),
                "currency": transaction.currency,
                "description": transaction.description,
                "category": transaction.category,
                "project": transaction.project,
                "counterparty": transaction.counterparty,
                "date": transaction.date.isoformat(),
                "created_at": transaction.created_at.isoformat() if transaction.created_at else None
            }
            transaction_list.append(transaction_data)
        
        return ToolResult.success(
            f"Found {len(transactions)} transactions",
            data={"transactions": transaction_list, "count": len(transactions)}
        )


@register_tool  
class GetFinanceReportTool(BaseTool):
    """Tool to get comprehensive finance report with EUR equivalents."""
    
    @property
    def name(self) -> str:
        return "get_finance_report"
    
    @property
    def description(self) -> str:
        return "Get comprehensive financial report with outstanding receivables"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "period": {"type": "string", "description": "Period (week, month, quarter, year)", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        # Calculate date range
        period = parameters.get("period", "month")
        today = date.today()
        
        if period == "week":
            start_date = today - timedelta(days=7)
            period_name = f"Week of {start_date.strftime('%B %d')}"
        elif period == "month":
            start_date = today.replace(day=1)
            period_name = today.strftime('%B %Y')
        elif period == "quarter":
            quarter_start = ((today.month - 1) // 3) * 3 + 1
            start_date = today.replace(month=quarter_start, day=1)
            period_name = f"Q{(today.month-1)//3 + 1} {today.year}"
        elif period == "year":
            start_date = today.replace(month=1, day=1)
            period_name = str(today.year)
        else:
            start_date = today - timedelta(days=30)
            period_name = "Last 30 Days"
        
        # Get transactions for period
        query = select(Finance).where(
            and_(
                Finance.user_id == context.user_id,
                Finance.date >= start_date
            )
        )
        
        result = await db_session.execute(query)
        transactions = result.scalars().all()
        
        # Calculate totals in EUR
        total_income_eur = Decimal('0')
        total_expenses_eur = Decimal('0')
        
        # Track outstanding receivables (pending income)
        outstanding_receivables = []
        
        for transaction in transactions:
            # Use EUR amount if available, otherwise original amount if EUR
            if transaction.eur_amount:
                eur_value = transaction.eur_amount
            elif transaction.currency == "EUR":
                eur_value = transaction.amount
            else:
                # Skip transactions without EUR conversion
                continue
                
            if transaction.type == "income":
                total_income_eur += eur_value
                # Check if it's a receivable (has counterparty, project suggests client work)
                if transaction.counterparty and transaction.project:
                    days_outstanding = (today - transaction.date).days
                    if days_outstanding > 30:  # Consider > 30 days as notable
                        outstanding_receivables.append({
                            "counterparty": transaction.counterparty,
                            "project": transaction.project,
                            "amount_eur": str(eur_value),
                            "days_outstanding": days_outstanding,
                            "date": transaction.date.isoformat()
                        })
            elif transaction.type == "expense":
                total_expenses_eur += eur_value
        
        net_eur = total_income_eur - total_expenses_eur
        
        # Format summary
        summary_text = f"💰 **FINANCIAL SUMMARY — {period_name}**\n\n"
        summary_text += f"**INCOME**          €{total_income_eur:,.0f}\n"
        summary_text += f"**EXPENSES**        €{total_expenses_eur:,.0f}\n"
        summary_text += f"**NET**             €{net_eur:,.0f}\n\n"
        
        if outstanding_receivables:
            summary_text += "**OUTSTANDING RECEIVABLES**\n"
            for receivable in outstanding_receivables:
                summary_text += f"• {receivable['counterparty']}: €{receivable['amount_eur']} ({receivable['days_outstanding']} days outstanding)\n"
        
        return ToolResult.success(
            summary_text,
            data={
                "period": period,
                "period_name": period_name,
                "total_income_eur": str(total_income_eur),
                "total_expenses_eur": str(total_expenses_eur),
                "net_eur": str(net_eur),
                "outstanding_receivables": outstanding_receivables,
                "transaction_count": len(transactions)
            }
        )