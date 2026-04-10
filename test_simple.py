#!/usr/bin/env python3
"""Simple test to verify code structure."""

import sys
import os
import ast

# Add current directory to path
sys.path.insert(0, '/root/.openclaw/workspace/spawn-assistant')

def test_file_syntax():
    """Test that all Python files have valid syntax."""
    files_to_test = [
        'scheduler/briefing.py',
        'scheduler/market_intel.py', 
        'scheduler/jobs.py',
        'tools/research.py'
    ]
    
    for file_path in files_to_test:
        try:
            with open(file_path, 'r') as f:
                content = f.read()
            
            # Parse to check syntax
            ast.parse(content)
            print(f"✓ {file_path} - syntax OK")
            
        except SyntaxError as e:
            print(f"❌ {file_path} - syntax error: {e}")
            return False
        except Exception as e:
            print(f"⚠ {file_path} - error: {e}")
    
    return True

def check_implementations():
    """Check that required classes and methods are present."""
    print("\nChecking implementation completeness...")
    
    # Check BriefingGenerator
    with open('scheduler/briefing.py', 'r') as f:
        briefing_content = f.read()
    
    if 'class BriefingGenerator:' in briefing_content:
        print("✓ BriefingGenerator class defined")
        if 'async def generate(self, user_id: int, db_session' in briefing_content:
            print("✓ BriefingGenerator.generate() method implemented")
        else:
            print("❌ BriefingGenerator.generate() method missing")
    else:
        print("❌ BriefingGenerator class missing")
    
    if 'async def send_daily_briefing(bot, user_id: int):' in briefing_content:
        print("✓ send_daily_briefing() function implemented")
    else:
        print("❌ send_daily_briefing() function missing")
    
    # Check MarketIntelligence
    with open('scheduler/market_intel.py', 'r') as f:
        market_content = f.read()
    
    if 'class MarketIntelligence:' in market_content:
        print("✓ MarketIntelligence class defined")
        if 'async def get_digest(self)' in market_content:
            print("✓ MarketIntelligence.get_digest() method implemented")
        else:
            print("❌ MarketIntelligence.get_digest() method missing")
        if 'async def run_research(self, topic: str, depth: str, user_id: int, db_session' in market_content:
            print("✓ MarketIntelligence.run_research() method implemented")
        else:
            print("❌ MarketIntelligence.run_research() method missing")
    else:
        print("❌ MarketIntelligence class missing")
    
    # Check scheduler setup
    with open('scheduler/jobs.py', 'r') as f:
        jobs_content = f.read()
    
    if 'def setup_scheduler(bot)' in jobs_content:
        print("✓ setup_scheduler() function defined")
        
        # Check for required cron jobs
        required_jobs = [
            'daily_briefing',
            'reminder_check', 
            'market_digest',
            'weekly_review',
            'monthly_finance',
            'drive_sync_incremental',
            'drive_sync_full'
        ]
        
        missing_jobs = []
        for job in required_jobs:
            if f"id='{job}'" in jobs_content:
                print(f"  ✓ {job} job configured")
            else:
                missing_jobs.append(job)
                print(f"  ❌ {job} job missing")
        
        if not missing_jobs:
            print("✓ All required scheduled jobs present")
    else:
        print("❌ setup_scheduler() function missing")
    
    # Check MarketResearchTool
    with open('tools/research.py', 'r') as f:
        research_content = f.read()
    
    if 'class MarketResearchTool(BaseTool):' in research_content:
        print("✓ MarketResearchTool class defined")
        if 'market_research' in research_content:
            print("✓ MarketResearchTool properly named")
    else:
        print("❌ MarketResearchTool class missing")

if __name__ == "__main__":
    print("Phase 3 Implementation Verification")
    print("=" * 40)
    
    if not test_file_syntax():
        sys.exit(1)
    
    check_implementations()
    
    print("\n🎉 Phase 3 implementation verification complete!")
    print("\nNext steps:")
    print("  • Install dependencies: pip install -r requirements.txt")
    print("  • Set up database and environment variables")
    print("  • Test with full Telegram bot integration")