"""Owner-only persistent Notes memory endpoints."""

from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from aegis.api.auth import deny
from aegis.api.conversation_history import authorize, respond
from aegis.api.workspaces import execute, read_payload
from aegis.security.request_storage import public_runtime
from aegis.storage import note_memory as storage


router = APIRouter(prefix="/memory")


def owner_only(request: Request):
    owner = authorize(request)

    if public_runtime() or owner != 1:
        deny(403, "Owner only")

    return owner


class Payload(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )


class ConversationCreate(Payload):
    mode: Literal["capture", "recall"]
    title: str = Field(min_length=1, max_length=160)


class ConversationUpdate(Payload):
    title: str = Field(min_length=1, max_length=160)
    archived: bool


class MessageCreate(Payload):
    body: str = Field(min_length=1, max_length=32000)


class CategoryCreate(Payload):
    name: str = Field(min_length=1, max_length=120)


class CategoryRename(Payload):
    name: str = Field(min_length=1, max_length=60)


class CategoryMerge(Payload):
    target_id: int = Field(ge=1)


class TagsUpdate(Payload):
    tags: list[str] = Field(max_length=30)


class RelationshipCreate(Payload):
    target_id: str = Field(max_length=36)
    kind: str = Field(min_length=1, max_length=60)


class MessageLink(Payload):
    message_id: str = Field(max_length=36)


class VersionRestore(Payload):
    revision: int = Field(ge=1)
    expected_revision: int = Field(ge=1)


async def operation(function, *args):
    return respond(
        await run_in_threadpool(
            execute, function, *args
        )
    )


@router.get("/conversations")
async def conversations(
    mode: Literal["capture", "recall"],
    owner: int = Depends(owner_only),
):
    return await operation(
        storage.list_conversations,
        owner, mode,
    )


@router.post("/conversations")
async def create_conversation(
    request: Request,
    owner: int = Depends(owner_only),
):
    item = await read_payload(
        request, ConversationCreate
    )

    return await operation(
        storage.create_conversation,
        owner, item.mode, item.title,
    )


@router.get("/conversations/{thread_id}")
async def conversation(
    thread_id: str,
    before: int = 2147483647,
    owner: int = Depends(owner_only),
):
    return await operation(
        storage.get_conversation,
        owner, thread_id, before,
    )


@router.post("/conversations/{thread_id}/messages")
async def append_message(
    thread_id: str,
    request: Request,
    owner: int = Depends(owner_only),
):
    item = await read_payload(
        request, MessageCreate
    )

    # Clients cannot forge assistant-role messages.
    return await operation(
        storage.append_message,
        owner, thread_id, "user", item.body,
    )


@router.patch("/conversations/{thread_id}")
async def update_conversation(
    thread_id: str,
    request: Request,
    owner: int = Depends(owner_only),
):
    item = await read_payload(
        request, ConversationUpdate
    )

    return await operation(
        storage.update_conversation,
        owner, thread_id,
        item.title, item.archived,
    )


@router.delete("/conversations/{thread_id}")
async def delete_conversation(
    thread_id: str,
    owner: int = Depends(owner_only),
):
    return await operation(
        storage.delete_conversation,
        owner, thread_id,
    )


@router.get("/categories")
async def categories(
    owner: int = Depends(owner_only),
):
    return await operation(
        storage.list_categories, owner
    )


@router.post("/categories")
async def create_category(
    request: Request,
    owner: int = Depends(owner_only),
):
    item = await read_payload(
        request, CategoryCreate
    )

    return await operation(
        storage.create_category,
        owner, item.name,
    )


@router.get("/items/{note_id}")
async def memory_details(
    note_id: str,
    owner: int = Depends(owner_only),
):
    return await operation(
        storage.memory_details,
        owner, note_id,
    )


@router.put("/items/{note_id}/tags")
async def update_tags(
    note_id: str,
    request: Request,
    owner: int = Depends(owner_only),
):
    item = await read_payload(
        request, TagsUpdate
    )

    return await operation(
        storage.replace_tags,
        owner, note_id, item.tags,
    )


@router.post("/items/{note_id}/relationships")
async def relationship(
    note_id: str,
    request: Request,
    owner: int = Depends(owner_only),
):
    item = await read_payload(
        request, RelationshipCreate
    )

    return await operation(
        storage.add_relationship,
        owner, note_id,
        item.target_id, item.kind,
    )


@router.post("/items/{note_id}/sources")
async def source_link(
    note_id: str,
    request: Request,
    owner: int = Depends(owner_only),
):
    item = await read_payload(
        request, MessageLink
    )

    return await operation(
        storage.link_message,
        owner, note_id, item.message_id,
    )


@router.get("/items/{note_id}/versions")
async def versions(
    note_id: str,
    owner: int = Depends(owner_only),
):
    return await operation(
        storage.versions,
        owner, note_id,
    )


@router.post("/items/{note_id}/restore")
async def restore(
    note_id: str,
    request: Request,
    owner: int = Depends(owner_only),
):
    item = await read_payload(
        request, VersionRestore
    )

    return await operation(
        storage.restore_version,
        owner, note_id,
        item.revision,
        item.expected_revision,
    )


@router.patch("/categories/{category_id}")
async def rename_category(
    category_id: int,
    request: Request,
    owner: int = Depends(owner_only),
):
    item = await read_payload(
        request, CategoryRename
    )

    return await operation(
        storage.rename_category,
        owner, category_id, item.name,
    )


@router.post("/categories/{category_id}/merge")
async def merge_categories(
    category_id: int,
    request: Request,
    owner: int = Depends(owner_only),
):
    item = await read_payload(
        request, CategoryMerge
    )

    return await operation(
        storage.merge_categories,
        owner, category_id, item.target_id,
    )
