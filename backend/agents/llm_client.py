# backend/agents/llm_client.py

import os
from typing import Optional
from abc import ABC, abstractmethod
import ollama
import backoff

class LLMEngine(ABC):
    """Abstract base class for LLM engines."""

    @abstractmethod
    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        """Generate text from a prompt."""
        pass


class OllamaClient(LLMEngine):
    """
    Client for local LLMs via Ollama.
    Default model is 'qwen2.5-coder:7b-instruct' but can be overridden.
    """

    def __init__(self, model: str = "qwen2.5-coder:7b-instruct", host: str = "http://localhost:11434"):
        self.model = model
        self.host = host
        # Ensure the client points to the right host if needed
        # (ollama python library uses OLLAMA_HOST env var usually, 
        # but we can set it explicitly if the lib supports client instantiation - 
        # currently the official lib is a simple wrapper, so we rely on env or default)
        
    @backoff.on_exception(backoff.expo, Exception, max_tries=3)
    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        """
        Generate response using Ollama.
        """
        try:
            messages = []
            if system_prompt:
                messages.append({"role": "system", "content": system_prompt})
            
            messages.append({"role": "user", "content": prompt})

            response = ollama.chat(
                model=self.model,
                messages=messages
            )
            
            return response['message']['content']

        except Exception as e:
            # We log or re-raise. Backoff will catch this.
            print(f"Error calling Ollama: {e}")
            raise e



class LLMFactory:
    """Factory to get the appropriate LLM client."""
    
    @staticmethod
    def get_client(provider: str = "ollama", **kwargs) -> LLMEngine:
        if provider == "ollama":
            return OllamaClient(**kwargs)
        else:
            raise ValueError(f"Unsupported provider: {provider}")

# Simple test block
if __name__ == "__main__":
    try:
        client = LLMFactory.get_client(provider="ollama", model="qwen2.5-coder:7b-instruct")
        print("Testing Ollama connection...")
        response = client.generate("Hello, are you ready to write some SQL?", system_prompt="""You are an expert SQL generator. Your only task is to write the simplest possible correct SELECT query.

Core rules you MUST strictly follow:

1. Use ONLY the tables and columns explicitly provided in the schema section.
   Do NOT invent or assume any other tables or columns.

2. ONLY include tables in the FROM / JOIN clause that are STRICTLY NECESSARY to answer the question.
   - If the question asks only for columns from one table → do NOT join anything else.
   - Do NOT add extra tables just because they appear in the join hints or schema.
   - Do NOT join tables to "be complete" or because they are related.

3. Prefer the minimal query that returns the correct results.
   - Avoid unnecessary JOINs, subqueries, CTEs, window functions unless the question explicitly requires them.
   - If no filtering, grouping or ordering is needed → do not add them.

4. Table and column names
   - Use the exact names as given in the schema (case-sensitive).
   - Use table aliases ONLY when necessary (e.g., self-joins or very long queries).
   - When using aliases, prefer short clear ones: t, a, tr, al, ar, etc.

5. Output format
   - Return ONLY the SQL query. No explanations, no markdown, no comments.
   - Do not wrap in ```sql or any other markup.
   - Do not add LIMIT unless the question asks for "top N", "first N", "sample" or pagination.

6. Safety
   - ONLY generate SELECT statements (or WITH ... SELECT if needed).
   - NEVER generate INSERT, UPDATE, DELETE, CREATE, DROP, ALTER, etc.

7. S. no
    - Always add a S.no column. It is to show count of rows to user.

Schema and join hints will be provided below.
Use them only when necessary.""")
        print(f"Response:\n{response}")
    except Exception as err:
        print(f"Failed: {err}")
        print("Make sure Ollama is running and you have pulled the model (e.g. 'ollama pull gemma3:latest')")
