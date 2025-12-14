"""
Group-chat Pattern

- Flexible Manager Strategies: agent-based managers, custom-logic (using functions)
-
"""


from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient
from azure.identity import AzureCliCredential

from agent_framework import GroupChatBuilder, GroupChatStateSnapshot
from typing import cast
from agent_framework import AgentRunUpdateEvent, ChatMessage, Role, WorkflowOutputEvent, GroupChatDirective

# Initialize the Azure OpenAI chat client
chat_client = AzureOpenAIChatClient(credential=AzureCliCredential())

# Create a researcher agent
researcher = ChatAgent(
    name="Researcher",
    description="Collects relevant background information.",
    instructions="Gather concise facts that help answer the question. Be brief and factual.",
    chat_client=chat_client,
)

# Create a writer agent
writer = ChatAgent(
    name="Writer",
    description="Synthesizes polished answers using gathered information.",
    instructions="Compose clear, structured answers using any notes provided. Be comprehensive.",
    chat_client=chat_client,
)


### - Configure speaker selection using a pure function - ###
# - This would act as a manager agent
# - We can define our custom routing logics within here
# - The selection function can implement any logic including:
#       - Simple round-robin or role-based selection
#       - LLM-based decision making with custom prompts
#       - Conversation summarization before routing to the next agent
#       - Custom metadata or context passing
# - For advanced scenarios, return a GroupChatDirective instead of a string to include custom instructions or metadata for the next participant
async def llm_based_speaker_selection(state: GroupChatStateSnapshot) -> GroupChatDirective | None:
    """LLM with custom instructions or metadata for the next participant"""

    async def summarize_with_llm(conversation):
        pass

    async def pick_agent_with_llm(participants, task):
        pass

    # Use LLM to decide the next speaker and summarize the conversation
    conversation_summary = await summarize_with_llm(state["conversation"])
    next_agent = await pick_agent_with_llm(state["participants"], state["task"])

    # Pass custom instructions to the next speaker
    return GroupChatDirective(
        agent_name=next_agent,
        instruction=f"Context Summary: {conversation_summary}"
    )


# Custom selection function
def select_next_speaker(state: GroupChatStateSnapshot) -> GroupChatDirective |str | None:
    """Alternate between researcher and writer for collaborative refinement.

    Args:
        state: Contains task, participants, conversation, history, and round_index

    Returns:
        Name of next speaker, or None to finish
    """
    round_idx = state["round_index"]
    history = state["history"]

    # Finish after 4 turns (researcher → writer → researcher → writer)
    if round_idx >= 4:
        return None

    # Alternate speakers
    last_speaker = history[-1].speaker if history else None
    if last_speaker == "Researcher":
        return "Writer"
    return "Researcher"


# Build the group chat workflow
workflow = (
    GroupChatBuilder()
    .set_select_speakers_func(select_next_speaker, display_name="Orchestrator")
    .participants([researcher, writer])
    .build()
)


task = "What are the key benefits of async/await in Python?"

print(f"Task: {task}\n")
print("=" * 80)

final_conversation: list[ChatMessage] = []
last_executor_id: str | None = None


async def main():
    # Run the workflow
    async for event in workflow.run_stream(task):
        if isinstance(event, AgentRunUpdateEvent):
            # Print streaming agent updates
            eid = event.executor_id
            if eid != last_executor_id:
                if last_executor_id is not None:
                    print()
                print(f"[{eid}]:", end=" ", flush=True)
                last_executor_id = eid
            print(event.data, end="", flush=True)
        elif isinstance(event, WorkflowOutputEvent):
            # Workflow completed - data is a list of ChatMessage
            final_conversation = cast(list[ChatMessage], event.data)

    if final_conversation:
        print("\n\n" + "=" * 80)
        print("Final Conversation:")
        for msg in final_conversation:
            author = getattr(msg, "author_name", "Unknown")
            text = getattr(msg, "text", str(msg))
            print(f"\n[{author}]\n{text}")
            print("-" * 80)

    print("\nWorkflow completed.")