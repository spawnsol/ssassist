#!/usr/bin/env python3
"""Test script for Phase 3 implementation."""

import asyncio
import sys
import os

# Add the current directory to Python path
sys.path.insert(0, '/root/.openclaw/workspace/spawn-assistant')

async def test_imports():
    """Test that all Phase 3 components import correctly."""
    try:
        print("Testing imports...")
        
        # Test BriefingGenerator
        from scheduler.briefing import BriefingGenerator, send_daily_briefing
        print("✓ BriefingGenerator imported successfully")
        
        # Test MarketIntelligence
        from scheduler.market_intel import MarketIntelligence
        print("✓ MarketIntelligence imported successfully")
        
        # Test research tools
        from tools.research import MarketResearchTool
        print("✓ Research tools imported successfully")
        
        # Test scheduler setup
        from scheduler.jobs import setup_scheduler
        print("✓ Scheduler setup imported successfully")
        
        print("\nAll imports successful! ✅")
        
        # Test basic functionality
        print("\nTesting basic functionality...")
        
        briefing_gen = BriefingGenerator()
        market_intel = MarketIntelligence()
        
        # Test market digest generation (should work without DB)
        try:
            digest = await market_intel.get_digest()
            print(f"✓ Market digest generated: {len(digest)} characters")
        except Exception as e:
            print(f"⚠ Market digest test failed: {e}")
        
        print("\nPhase 3 implementation test complete!")
        return True
        
    except Exception as e:
        print(f"❌ Import test failed: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = asyncio.run(test_imports())
    sys.exit(0 if success else 1)