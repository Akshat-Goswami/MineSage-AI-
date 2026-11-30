from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import current_user
from app.db.session import get_db
from app.models.documents import Conversation, ConversationMessage
from app.models.entities import User
from app.schemas.assistant import AssistantReply, ConversationCreate, ConversationDetail, ConversationOut, ConversationRename, MessageCreate
from app.services.assistant import authorize_project, conversation_out, get_owned_conversation, message_out, send_message
from app.services.audit import record
from app.services.llm_provider import LLMProviderError

router = APIRouter(tags=["assistant"])


@router.post("/projects/{project_id}/assistant/conversations", response_model=ConversationOut, status_code=201)
def create_conversation(project_id: UUID, data: ConversationCreate, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = authorize_project(db, user, project_id)
    conversation = Conversation(organization_id=project.organization_id, project_id=project.id, owner_id=user.id, title=data.title.strip())
    db.add(conversation)
    db.flush()
    record(db, user, "assistant.conversation_created", "conversation", str(conversation.id), organization_id=project.organization_id)
    db.commit()
    db.refresh(conversation)
    return conversation_out(conversation)


@router.get("/projects/{project_id}/assistant/conversations", response_model=list[ConversationOut])
def list_conversations(project_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = authorize_project(db, user, project_id)
    rows = db.scalars(select(Conversation).where(Conversation.project_id == project.id, Conversation.organization_id == project.organization_id, Conversation.owner_id == user.id).order_by(Conversation.updated_at.desc()).limit(100)).all()
    return [conversation_out(row) for row in rows]


@router.get("/projects/{project_id}/assistant/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(project_id: UUID, conversation_id: UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = authorize_project(db, user, project_id)
    conversation = get_owned_conversation(db, user, project, conversation_id)
    messages = db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == conversation.id).order_by(ConversationMessage.created_at, ConversationMessage.id)).all()
    return {**conversation_out(conversation), "messages": [message_out(message) for message in messages]}


@router.patch("/projects/{project_id}/assistant/conversations/{conversation_id}", response_model=ConversationOut)
def rename_conversation(project_id: UUID, conversation_id: UUID, data: ConversationRename, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = authorize_project(db, user, project_id)
    conversation = get_owned_conversation(db, user, project, conversation_id)
    conversation.title = data.title.strip()
    record(db, user, "assistant.conversation_renamed", "conversation", str(conversation.id), organization_id=project.organization_id)
    db.commit()
    db.refresh(conversation)
    return conversation_out(conversation)


@router.delete("/projects/{project_id}/assistant/conversations/{conversation_id}", status_code=204)
def delete_conversation(project_id: UUID, conversation_id: UUID, response: Response, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = authorize_project(db, user, project_id)
    conversation = get_owned_conversation(db, user, project, conversation_id)
    record(db, user, "assistant.conversation_deleted", "conversation", str(conversation.id), organization_id=project.organization_id)
    db.delete(conversation)
    db.commit()
    response.status_code = status.HTTP_204_NO_CONTENT


@router.post("/projects/{project_id}/assistant/conversations/{conversation_id}/messages", response_model=AssistantReply)
def post_message(project_id: UUID, conversation_id: UUID, data: MessageCreate, db: Session = Depends(get_db), user: User = Depends(current_user)):
    project = authorize_project(db, user, project_id)
    conversation = get_owned_conversation(db, user, project, conversation_id)
    try:
        user_message, assistant_message, retrieval = send_message(db, user, project_id, conversation, data.content)
    except LLMProviderError as exc:
        record(db, user, "assistant.message_failed", "conversation", str(conversation.id), {"error_code": exc.code}, organization_id=project.organization_id)
        db.commit()
        status_code = 503 if exc.code != "provider_rate_limited" else 429
        raise HTTPException(status_code, detail={"code": exc.code, "message": str(exc)}) from None
    return {"conversation_id": conversation.id, "user_message": user_message, "assistant_message": assistant_message, "retrieval": retrieval, "preliminary": True}
