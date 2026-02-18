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
    Default model is 'gemma3:latest' (lightweight) but can be overridden.
    """

    def __init__(self, model: str = "gemma3:latest", host: str = "http://localhost:11434"):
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
        client = LLMFactory.get_client(provider="ollama", model="gemma3:latest")
        print("Testing Ollama connection...")
        response = client.generate("Hello, are you ready to write some SQL?", system_prompt="You are a helpful SQL assistant.")
        print(f"Response:\n{response}")
    except Exception as err:
        print(f"Failed: {err}")
        print("Make sure Ollama is running and you have pulled the model (e.g. 'ollama pull gemma3:latest')")
