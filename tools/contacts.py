from typing import Dict, Any, List
from datetime import date, datetime, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_

from .base import BaseTool, ToolResult, UserContext
from .registry import register_tool
from db.models import Contact


@register_tool
class AddContactTool(BaseTool):
    """Tool to add a new contact."""
    
    @property
    def name(self) -> str:
        return "add_contact"
    
    @property
    def description(self) -> str:
        return "Add a new contact with name and details"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "name": {"type": "string", "description": "Contact name"},
            "relationship": {"type": "string", "description": "Relationship type", "required": False},
            "birthday": {"type": "string", "description": "Birthday (YYYY-MM-DD)", "required": False},
            "company": {"type": "string", "description": "Company name", "required": False},
            "notes": {"type": "string", "description": "Additional notes", "required": False},
            "importance": {"type": "integer", "description": "Importance level 1-5", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["name"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        # Parse birthday
        birthday = None
        if birthday_str := parameters.get("birthday"):
            try:
                birthday = datetime.strptime(birthday_str, "%Y-%m-%d").date()
            except ValueError:
                return ToolResult.error("Invalid birthday format. Use YYYY-MM-DD.")
        
        contact = Contact(
            user_id=context.user_id,
            name=parameters["name"],
            relationship=parameters.get("relationship"),
            birthday=birthday,
            company=parameters.get("company"),
            notes=parameters.get("notes"),
            importance=parameters.get("importance")
        )
        
        db_session.add(contact)
        await db_session.commit()
        
        return ToolResult.success(
            f"Added contact: {contact.name}",
            data={
                "contact_id": str(contact.id),
                "name": contact.name,
                "relationship": contact.relationship,
                "company": contact.company
            }
        )


@register_tool
class SearchContactsTool(BaseTool):
    """Tool to search contacts by name or company."""
    
    @property
    def name(self) -> str:
        return "search_contacts"
    
    @property
    def description(self) -> str:
        return "Search contacts by name, company, or relationship"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "query": {"type": "string", "description": "Search query", "required": False},
            "relationship": {"type": "string", "description": "Filter by relationship", "required": False},
            "company": {"type": "string", "description": "Filter by company", "required": False},
            "limit": {"type": "integer", "description": "Maximum number of contacts", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        query = select(Contact).where(Contact.user_id == context.user_id)
        
        # Search in name and company
        if search_query := parameters.get("query"):
            query = query.where(
                or_(
                    Contact.name.ilike(f"%{search_query}%"),
                    Contact.company.ilike(f"%{search_query}%")
                )
            )
        
        # Filter by relationship
        if relationship := parameters.get("relationship"):
            query = query.where(Contact.relationship.ilike(f"%{relationship}%"))
        
        # Filter by company
        if company := parameters.get("company"):
            query = query.where(Contact.company.ilike(f"%{company}%"))
        
        query = query.order_by(Contact.name.asc())
        
        if limit := parameters.get("limit", 20):
            query = query.limit(limit)
        
        result = await db_session.execute(query)
        contacts = result.scalars().all()
        
        contact_list = []
        for contact in contacts:
            contact_data = {
                "id": str(contact.id),
                "name": contact.name,
                "relationship": contact.relationship,
                "company": contact.company,
                "birthday": contact.birthday.isoformat() if contact.birthday else None,
                "importance": contact.importance,
                "last_interaction": contact.last_interaction.isoformat() if contact.last_interaction else None
            }
            contact_list.append(contact_data)
        
        return ToolResult.success(
            f"Found {len(contacts)} contacts",
            data={"contacts": contact_list, "count": len(contacts)}
        )


@register_tool
class GetUpcomingBirthdaysTool(BaseTool):
    """Tool to get upcoming birthdays."""
    
    @property
    def name(self) -> str:
        return "get_upcoming_birthdays"
    
    @property
    def description(self) -> str:
        return "Get upcoming birthdays within specified days"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "days_ahead": {"type": "integer", "description": "Days to look ahead", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        days_ahead = parameters.get("days_ahead", 30)
        today = date.today()
        
        # Get contacts with birthdays
        query = select(Contact).where(
            and_(
                Contact.user_id == context.user_id,
                Contact.birthday.isnot(None)
            )
        )
        
        result = await db_session.execute(query)
        contacts = result.scalars().all()
        
        upcoming_birthdays = []
        for contact in contacts:
            if not contact.birthday:
                continue
            
            # Calculate this year's birthday
            this_year_birthday = contact.birthday.replace(year=today.year)
            
            # If birthday already passed this year, consider next year
            if this_year_birthday < today:
                this_year_birthday = contact.birthday.replace(year=today.year + 1)
            
            days_until = (this_year_birthday - today).days
            
            if days_until <= days_ahead:
                upcoming_birthdays.append({
                    "id": str(contact.id),
                    "name": contact.name,
                    "relationship": contact.relationship,
                    "birthday": contact.birthday.isoformat(),
                    "this_year_birthday": this_year_birthday.isoformat(),
                    "days_until": days_until
                })
        
        # Sort by days until birthday
        upcoming_birthdays.sort(key=lambda x: x["days_until"])
        
        return ToolResult.success(
            f"Found {len(upcoming_birthdays)} upcoming birthdays",
            data={"birthdays": upcoming_birthdays, "count": len(upcoming_birthdays)}
        )


@register_tool
class UpdateContactInteractionTool(BaseTool):
    """Tool to update last interaction date for a contact."""
    
    @property
    def name(self) -> str:
        return "update_contact_interaction"
    
    @property
    def description(self) -> str:
        return "Update the last interaction date for a contact"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "contact_id": {"type": "string", "description": "Contact ID"},
            "interaction_date": {"type": "string", "description": "Interaction date (YYYY-MM-DD)", "required": False}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["contact_id"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        contact_id = parameters["contact_id"]
        
        # Parse interaction date
        interaction_date = date.today()
        if date_str := parameters.get("interaction_date"):
            try:
                interaction_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            except ValueError:
                return ToolResult.error("Invalid date format. Use YYYY-MM-DD.")
        
        query = select(Contact).where(
            and_(Contact.id == contact_id, Contact.user_id == context.user_id)
        )
        result = await db_session.execute(query)
        contact = result.scalar_one_or_none()
        
        if not contact:
            return ToolResult.error("Contact not found")
        
        contact.last_interaction = interaction_date
        await db_session.commit()
        
        return ToolResult.success(
            f"Updated interaction date for {contact.name}",
            data={
                "contact_id": str(contact.id),
                "name": contact.name,
                "last_interaction": contact.last_interaction.isoformat()
            }
        )


@register_tool
class LogInteractionTool(BaseTool):
    """Tool to log interaction with a contact (by name or ID)."""
    
    @property
    def name(self) -> str:
        return "log_interaction"
    
    @property
    def description(self) -> str:
        return "Log interaction with a contact by name or ID"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "contact_name_or_id": {"type": "string", "description": "Contact name or ID"}
        }
    
    @property
    def required_parameters(self) -> List[str]:
        return ["contact_name_or_id"]
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        name_or_id = parameters["contact_name_or_id"]
        
        # Try to find by ID first
        try:
            contact_id = int(name_or_id)
            query = select(Contact).where(
                and_(Contact.id == contact_id, Contact.user_id == context.user_id)
            )
        except ValueError:
            # Search by name
            query = select(Contact).where(
                and_(
                    Contact.user_id == context.user_id,
                    Contact.name.ilike(f"%{name_or_id}%")
                )
            )
        
        result = await db_session.execute(query)
        contact = result.scalar_one_or_none()
        
        if not contact:
            return ToolResult.error(f"Contact not found: {name_or_id}")
        
        contact.last_interaction = date.today()
        await db_session.commit()
        
        return ToolResult.success(
            f"Logged interaction with {contact.name}",
            data={
                "contact_id": str(contact.id),
                "name": contact.name,
                "last_interaction": contact.last_interaction.isoformat()
            }
        )


@register_tool
class GetContactsNeedingTouchupTool(BaseTool):
    """Tool to get contacts that need touchup (haven't been contacted recently)."""
    
    @property
    def name(self) -> str:
        return "get_contacts_needing_touchup"
    
    @property
    def description(self) -> str:
        return "Get important contacts that haven't been touched up recently"
    
    @property
    def parameters(self) -> Dict[str, Dict[str, Any]]:
        return {
            "days_since": {"type": "integer", "description": "Days since last interaction", "required": False}
        }
    
    async def execute(
        self,
        parameters: Dict[str, Any],
        context: UserContext,
        db_session: AsyncSession
    ) -> ToolResult:
        days_since = parameters.get("days_since", 14)
        cutoff_date = date.today() - timedelta(days=days_since)
        
        # Get important contacts (importance ≤ 2) not touched recently
        query = select(Contact).where(
            and_(
                Contact.user_id == context.user_id,
                Contact.importance <= 2,
                or_(
                    Contact.last_interaction < cutoff_date,
                    Contact.last_interaction.is_(None)
                )
            )
        ).order_by(Contact.importance.asc(), Contact.last_interaction.asc())
        
        result = await db_session.execute(query)
        contacts = result.scalars().all()
        
        contact_list = []
        for contact in contacts:
            days_since_contact = None
            if contact.last_interaction:
                days_since_contact = (date.today() - contact.last_interaction).days
            
            contact_list.append({
                "id": str(contact.id),
                "name": contact.name,
                "relationship": contact.relationship,
                "company": contact.company,
                "importance": contact.importance,
                "last_interaction": contact.last_interaction.isoformat() if contact.last_interaction else None,
                "days_since_contact": days_since_contact
            })
        
        return ToolResult.success(
            f"Found {len(contacts)} contacts needing touchup",
            data={"contacts": contact_list, "count": len(contacts)}
        )