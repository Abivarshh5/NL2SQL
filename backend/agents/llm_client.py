# backend/agents/llm_client.py

import os
import time
import logging
from typing import Optional
from abc import ABC, abstractmethod
import backoff

logger = logging.getLogger(__name__)

DEFAULT_SYSTEM_PROMPT = """You are an expert SQL generator. YOU MUST RETURN ONLY THE SQL QUERY.
NO EXPLANATIONS, NO COMMENTS, NO MARKDOWN, NO THINKING, NO <think> BLOCKS whatsoever.

Core rules you MUST strictly follow:
1. ONLY return the SQL. If you include any text or <think> tags, the system will crash.
2. Use ONLY the tables and columns explicitly provided in the schema section.
3. Use exact names as given in the schema (case-sensitive).
4. Do NOT wrap in ```sql or any other markup.

If you understand, start the response directly with SELECT.
"""

LITE_SYSTEM_PROMPT = """You are a SQL generator. Write ONLY SQL starting with SELECT.
Rules:
1. Use ONLY the provided schema. Do NOT invent columns.
2. Avoid unnecessary JOINs and subqueries.
3. Use exact table/column names as shown in schema.
Output SQL only - no explanations.
"""

class LLMEngine(ABC):
    """Abstract base class for LLM engines."""

    @abstractmethod
    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        """Generate text from a prompt."""
        pass


class LlamaCppClient(LLMEngine):
    """
    Client for local LLMs via llama-cpp-python.
    Loads a .gguf model file directly — faster cold start than Ollama.
    """

    def __init__(
        self,
        model_path: str = r"C:\Users\avant\models\qwen2.5-coder-7b-instruct-q4_k_m.gguf",
        n_ctx: int = 4096,
        n_gpu_layers: int = 0,   # 0 = CPU only; set > 0 to offload layers to GPU
        verbose: bool = False,
        system_prompt: Optional[str] = None,
    ):
        from llama_cpp import Llama
        logger.info(f"Loading llama.cpp model from: {model_path}")
        t0 = time.time()
        self.llm = Llama(
            model_path=model_path,
            n_ctx=n_ctx,
            n_gpu_layers=n_gpu_layers,
            verbose=verbose,
        )
        logger.info(f"Model loaded in {time.time() - t0:.2f} seconds")
        self.model_path = model_path
        self.system_prompt = system_prompt

    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        """
        Generate SQL using llama.cpp in chat-completion mode.
        """
        t0 = time.time()
        messages = []
        # Use provided system_prompt, fall back to stored one
        sp = system_prompt or self.system_prompt
        if sp:
            messages.append({"role": "system", "content": sp})
        messages.append({"role": "user", "content": prompt})

        try:
            response = self.llm.create_chat_completion(
                messages=messages,
                max_tokens=256,
                temperature=0.0,
                stop=[";", "\n\n"],
            )
            sql = response["choices"][0]["message"]["content"].strip()
        except Exception as e:
            logger.error(f"llama.cpp error: {e}")
            raise e

        took = time.time() - t0
        logger.info(f"llama.cpp inference took {took:.2f} seconds | prompt tokens: ~{len(prompt)//4}")
        return sql


class OllamaClient(LLMEngine):
    """
    Client for local LLMs via Ollama.
    Default model is 'qwen2.5-coder:7b-instruct' but can be overridden.
    """

    def __init__(self, model: str = "qwen2.5-coder:7b-instruct", host: str = "http://localhost:11434", system_prompt: Optional[str] = None):
        self.model = model
        self.host = host
        self.system_prompt = system_prompt

    @backoff.on_exception(backoff.expo, Exception, max_tries=3)
    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        import ollama
        t0 = time.time()
        try:
            messages = []
            # Use provided system_prompt, fall back to stored one
            sp = system_prompt or self.system_prompt
            if sp:
                messages.append({"role": "system", "content": sp})
            messages.append({"role": "user", "content": prompt})
            response = ollama.chat(
                model=self.model,
                messages=messages,
                options={"num_predict": 256, "temperature": 0.0}
            )
            sql = response['message']['content'].strip()
        except Exception as e:
            logger.error(f"Ollama error: {e}")
            raise e

        took = time.time() - t0
        logger.info(f"Ollama call took {took:.2f} seconds | prompt tokens: ~{len(prompt)//4}")
        return sql


class LlamaServerClient(LLMEngine):
    """
    Client for llama.cpp server using the OpenAI-compatible API.
    Expects llama-server.exe to be running on localhost:8080.
    """

    def __init__(self, host: str = "http://localhost:8080/v1", model: str = "local-model", system_prompt: Optional[str] = None):
        self.host = host
        self.model = model
        self.system_prompt = system_prompt

    @backoff.on_exception(backoff.expo, Exception, max_tries=3)
    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        from openai import OpenAI
        
        client = OpenAI(
            base_url=self.host,
            api_key="not-needed"
        )
        
        t0 = time.time()
        messages = []
        # Use provided system_prompt, fall back to stored one
        sp = system_prompt or self.system_prompt
        if sp:
            messages.append({"role": "system", "content": sp})
        messages.append({"role": "user", "content": prompt})
        
        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=0.0,
                max_tokens=256,
                stop=[";", "\n\n"]
            )
            sql = response.choices[0].message.content.strip()
        except Exception as e:
            logger.error(f"LlamaServer error: {e}")
            raise e

        took = time.time() - t0
        logger.info(f"LlamaServer inference took {took:.2f} seconds | prompt tokens: ~{len(prompt)//4}")
        return sql


class GroqClient(LLMEngine):
    """Client for Groq API (OpenAI-compatible chat completions)."""

    def __init__(self, model: str = "mixtral-8x7b-32768", api_key: Optional[str] = None, system_prompt: Optional[str] = None):
        self.model = model
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        self.system_prompt = system_prompt

    @backoff.on_exception(backoff.expo, Exception, max_tries=3)
    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        from groq import Groq
        if not self.api_key:
            raise ValueError("GROQ_API_KEY is not set")

        client = Groq(api_key=self.api_key)
        t0 = time.time()
        messages = []
        sp = system_prompt or self.system_prompt
        if sp:
            messages.append({"role": "system", "content": sp})
        messages.append({"role": "user", "content": prompt})

        response = client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.0,
            max_tokens=256,
            stop=[";", "\n\n"],
        )
        sql = response.choices[0].message.content.strip()
        took = time.time() - t0
        logger.info(f"Groq call took {took:.2f} seconds | prompt tokens: ~{len(prompt)//4}")
        return sql


class OpenAIClient(LLMEngine):
    """Client for OpenAI chat completions."""

    def __init__(self, model: str = "gpt-4o-mini", api_key: Optional[str] = None, system_prompt: Optional[str] = None):
        self.model = model
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.system_prompt = system_prompt

    @backoff.on_exception(backoff.expo, Exception, max_tries=3)
    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        from openai import OpenAI
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is not set")

        client = OpenAI(api_key=self.api_key)
        t0 = time.time()
        messages = []
        sp = system_prompt or self.system_prompt
        if sp:
            messages.append({"role": "system", "content": sp})
        messages.append({"role": "user", "content": prompt})

        response = client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.0,
            max_tokens=256,
            stop=[";", "\n\n"],
        )
        sql = response.choices[0].message.content.strip()
        took = time.time() - t0
        logger.info(f"OpenAI call took {took:.2f} seconds | prompt tokens: ~{len(prompt)//4}")
        return sql


class LLMFactory:
    """Factory to get the appropriate LLM client."""

    @staticmethod
    def get_client(provider: str = "llama_cpp", **kwargs) -> LLMEngine:
        provider = provider.replace("-", "_").replace(".", "_")
        if provider == "llama_cpp":
            return LlamaCppClient(**kwargs)
        elif provider == "llama_server":
            return LlamaServerClient(**kwargs)
        elif provider == "ollama":
            return OllamaClient(**kwargs)
        elif provider == "groq":
            return GroqClient(**kwargs)
        elif provider == "openai":
            return OpenAIClient(**kwargs)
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
