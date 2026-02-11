import requests
import json

ENDPOINT = 'https://b8k3c0rv3zuq.share.zrok.io'

HEADERS = {
    'Content-Type': 'application/json',
}

# Test 1: List models (this should be fast)
print("Testing connection...")
try:
    response = requests.get(f'{ENDPOINT}/api/tags', headers=HEADERS, timeout=30)
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        data = response.json()
        print("Models:", json.dumps(data, indent=2))
    elif response.status_code == 403:
        print("Error: 403 Forbidden")
        print("Ollama needs OLLAMA_ORIGINS=* set on the server.")
    else:
        print(f"Error: {response.status_code}")
        print(f"Response: {response.text[:500]}")
except requests.exceptions.Timeout:
    print("Timeout: List models request took too long")
except requests.exceptions.RequestException as e:
    print(f"Connection error: {e}")

# Test 2: Simple chat with streaming (better for long responses through tunnels)
print("\nTesting chat with streaming...")
try:
    response = requests.post(
        f'{ENDPOINT}/api/chat',
        headers=HEADERS,
        json={
            'model': 'deepseek-r1',
            'messages': [{'role': 'user', 'content': 'Say hello in one sentence!'}],
            'stream': True  # Use streaming
        },
        timeout=300,  # 5 minutes for LLM inference
        stream=True   # Important for streaming responses
    )
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        print("Response (streaming):")
        full_response = ""
        for line in response.iter_lines():
            if line:
                try:
                    chunk = json.loads(line)
                    if 'message' in chunk and 'content' in chunk['message']:
                        content = chunk['message']['content']
                        print(content, end='', flush=True)
                        full_response += content
                except json.JSONDecodeError:
                    pass
        print("\n")  # Newline after streaming
        print(f"\n✓ Complete response received ({len(full_response)} chars)")
    else:
        print(f"Error: {response.status_code}")
        print(f"Response: {response.text[:500]}")
except requests.exceptions.Timeout:
    print("Timeout: Chat request took longer than 5 minutes")
except requests.exceptions.RequestException as e:
    print(f"Connection error: {e}")

# Test 3: Non-streaming with very long timeout (alternative approach)
print("\nTesting chat without streaming...")
try:
    response = requests.post(
        f'{ENDPOINT}/api/chat',
        headers=HEADERS,
        json={
            'model': 'deepseek-r1',
            'messages': [{'role': 'user', 'content': 'Say hello in one sentence!'}],
            'stream': False
        },
        timeout=300,  # 5 minutes for LLM inference
    )
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        print("Response:", response.json()['message']['content'])
    else:
        print(f"Error: {response.status_code}")
        print(f"Response: {response.text[:500]}")
except requests.exceptions.Timeout:
    print("Timeout: Chat request took longer than 5 minutes")
except requests.exceptions.RequestException as e:
    print(f"Connection error: {e}")