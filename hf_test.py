import os, aiohttp, asyncio
from dotenv import load_dotenv

load_dotenv()

KEY = os.getenv("HF_API_KEY")
MODEL = "mistralai/Mistral-7B-Instruct-v0.2"
URL = f"https://api-inference.huggingface.co/models/{MODEL}"
print("URL:", URL, "\nKEY starts:", (KEY or "")[:8])

async def go():
    async with aiohttp.ClientSession() as s:
        r = await s.post(
            URL,
            headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
            json={
                "inputs": "<|user|>\nПривет!</s>\n<|assistant|>\n",
                "parameters": {"max_new_tokens": 16, "return_full_text": False},
                "options": {"wait_for_model": True, "use_cache": False}
            }
        )
        print("STATUS:", r.status)
        print("TEXT:", (await r.text())[:500])

asyncio.run(go())
