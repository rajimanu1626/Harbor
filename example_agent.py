from langchain.agents import create_agent
from langchain_ollama import ChatOllama

from app.langchain_tool import HarborSearchResults

llm = ChatOllama(model="llama3.2", temperature=0)
tools = [HarborSearchResults(max_results=3)]

agent = create_agent(
    model=llm,
    tools=tools,
    system_prompt="You are a helpful assistant with access to web search.",
    debug=True,
)

result = agent.invoke(
    {"messages": [{"role": "user", "content": "What are the latest developments in fusion energy?"}]}
)
print(result["messages"][-1].content)
