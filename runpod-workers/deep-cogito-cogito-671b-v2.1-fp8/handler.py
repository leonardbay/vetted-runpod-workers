import os
import runpod
import json
import logging
from typing import Optional
from utils import JobInput
from engine import vLLMEngine, OpenAIvLLMEngine
from utils import calculate_cost

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def extract_completion_tokens_from_stream(stream_str: list) -> Optional[int]:
    """
    Extract completion_tokens from a streaming response string.

    Args:
        stream_str: The streaming response string containing multiple data chunks

    Returns:
        The completion_tokens value or None if not found
    """
    try:
        # Split by lines and look for the usage chunk
        print(stream_str)
        for chunk in reversed(stream_str):
            lines = chunk.split('\n')
    
            for line in lines:
                if line.startswith('data: ') and '"usage"' in line:
                    # Remove 'data: ' prefix and parse JSON
                    json_str = line[6:]  # Remove "data: " prefix
                    print(json_str)
                    if json_str.strip() == "[DONE]":
                        continue
    
                    data = json.loads(json_str)
                    if "usage" in data and "total_tokens" in data["usage"]:
                        return data["usage"]["total_tokens"]
    
    except (json.JSONDecodeError, KeyError) as e:
        print(f"Failed to extract completion tokens: {e}")

    return None


vllm_engine = vLLMEngine()
OpenAIvLLMEngine = OpenAIvLLMEngine(vllm_engine)

async def handler(job):
    job_input = JobInput(job["input"])
    engine = OpenAIvLLMEngine if job_input.openai_route else vllm_engine
    
    # Check if streaming is enabled with usage
    if job_input.openai_input and job_input.openai_input.get("stream"):
        job_input.openai_input["stream_options"] = {"include_usage": True}


    is_streaming_with_usage = (
        job_input.openai_input and 
        job_input.openai_input.get("stream") and 
        job_input.openai_input.get("stream_options", {}).get("include_usage", False)
    )


    # Calculate cost using actual token counts
    results_generator = engine.generate(job_input)
    
    if is_streaming_with_usage:
        # Collect all streaming chunks
        collected_chunks = []
        async for batch in results_generator:
            if isinstance(batch, str):
                collected_chunks.append(batch)
            yield batch
                
        # Extract usage from the final chunk
        completion_tokens = extract_completion_tokens_from_stream(collected_chunks)
        
        if completion_tokens:
            # Calculate cost based on completion_tokens
            cost = calculate_cost(completion_tokens)
            
            # Create output with cost information
            output_dict = {
                "usage": {
                    "total_tokens": completion_tokens,
                },
                "cost": cost
            }
            yield output_dict
        else:
            # charge a small amount for running the request
            yield {"cost": os.getenv("COST_PER_TOKEN", "0.00001") * 500}
       
    else:
        # Non-streaming or streaming without usage - yield as before
        async for batch in results_generator:
            # simple request cost 
            # token based cost calculation
            usage = batch.get("usage", {}) if isinstance(batch, dict) else {}
            
            if usage:
                total_tokens = usage["input"] + usage["output"] if "input" in usage and "output" in usage else usage["total_tokens"]
                batch["cost"] = calculate_cost(total_tokens)

            yield batch

runpod.serverless.start(
    {
        "handler": handler,
        "concurrency_modifier": lambda x: vllm_engine.max_concurrency,
        "return_aggregate_stream": True,
    }
)




