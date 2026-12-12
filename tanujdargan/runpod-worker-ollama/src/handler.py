"""
RunPod Serverless Handler for Pear Care Unified API
Wraps the FastAPI application for RunPod serverless deployment
"""

import runpod
import os
from utils import JobInput
from engine import OllamaEngine, OllamaOpenAiEngine

DEFAULT_MAX_CONCURRENCY = 8
max_concurrency = int(os.getenv("MAX_CONCURRENCY", DEFAULT_MAX_CONCURRENCY))

            # Only require auth if secrets are configured
            if (vercel_secret or jwt_secret) and not api_key:
                return {"error": "Missing API key"}
        
        # Extract consultation parameters
        symptoms = data.get("symptoms", "")
        patient_data = data.get("patient_data", {})
        session_id = data.get("session_id")
        
        if not symptoms:
            return {"error": "No symptoms provided"}
        
        print(f"🏥 Langchain consultation for symptoms: {symptoms[:50]}...")
        
        # Run consultation workflow
        consultation_results = []
        async for update in langchain_orchestrator.run_consultation(
            user_input=symptoms,
            patient_data=patient_data,
            session_id=session_id
        ):
            consultation_results.append(update)
            
            # Limit results for RunPod response size
            if len(consultation_results) >= 20:
                break
        
        return {
            "session_id": session_id,
            "consultation_updates": consultation_results,
            "total_updates": len(consultation_results)
        }
    
    except Exception as e:
        print(f"❌ Langchain consultation error: {e}")
        return {"error": str(e)}

def handle_models_list():
    """Handle models list request"""
    try:
        models = ["phraser", "main", "langchain", "medgemma:27b"]
        
        return {
            "data": [
                {
                    "id": model,
                    "object": "model",
                    "created": int(time.time()),
                    "owned_by": "pear-care"
                } for model in models
            ]
        }
    
    except Exception as e:
        return {"error": str(e)}

# Pre-warm the handler
def warm_handler():
    """Pre-warm the handler for faster cold starts"""
    try:
        print("🔥 Warming up handler...")
        
        # Test basic functionality
        test_job = {
            "input": {
                "endpoint": "health",
                "method": "GET"
            }
        }
        
        result = handler(test_job)
        print(f"✅ Handler warmed up: {result.get('status', 'unknown')}")
        
    except Exception as e:
        print(f"⚠️ Handler warmup failed: {e}")

if __name__ == "__main__":
    # Set up asyncio event loop policy for better performance
    if sys.platform == 'linux':
        asyncio.set_event_loop_policy(uvloop.EventLoopPolicy())

    # Pre-warm the handler
    warm_handler()

    # Start RunPod serverless with concurrency control
    print("🚀 Starting RunPod Serverless Handler")
    print(f"📊 Max concurrency: {max_concurrency}")
    runpod.serverless.start({
        "handler": handler,
        "concurrency_modifier": lambda x: max_concurrency,
        "return_aggregate_stream": True,
    })