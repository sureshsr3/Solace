from google import genai
from configuration import gemini

key, model = gemini()

client = genai.Client(
    api_key=key
)

# Create a conversation session
chat = client.chats.create(
    model=model
)

print("Personal AI Assistant v0.1")
print("Type 'exit' to quit.")

while True:

    user_input = input("\nYou: ").strip()

    if user_input.lower() == "exit":
        print("Assistant: Goodbye!")
        break

    if not user_input:
        continue

    try:
        response = chat.send_message(user_input)
        print(f"\nAssistant: {response.text}")

    except Exception as error:
        print(f"Error: {type(error).__name__}")

    