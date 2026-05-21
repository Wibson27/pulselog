"""Unit tests for shared Pydantic schemas."""

import pytest
from pydantic import ValidationError

from shared.schemas import (
    EventBatch,
    EventCreate,
    ProjectCreate,
    UserRegister,
)


class TestEventCreate:
    def test_minimal(self):
        event = EventCreate(event="page_view")
        assert event.event == "page_view"
        assert event.properties == {}
        assert event.actor_id is None
        assert event.timestamp is None

    def test_full(self):
        event = EventCreate(
            event="purchase",
            properties={"amount": 49.99, "currency": "USD"},
            actor_id="user_123",
        )
        assert event.event == "purchase"
        assert event.properties["amount"] == 49.99

    def test_empty_name_rejected(self):
        with pytest.raises(ValidationError):
            EventCreate(event="")

    def test_blank_name_rejected(self):
        with pytest.raises(ValidationError):
            EventCreate(event="   ")

    def test_long_name_rejected(self):
        with pytest.raises(ValidationError):
            EventCreate(event="x" * 201)

    def test_strips_whitespace(self):
        event = EventCreate(event="  page_view  ")
        assert event.event == "page_view"


class TestEventBatch:
    def test_valid_batch(self):
        batch = EventBatch(
            events=[
                EventCreate(event="page_view"),
                EventCreate(event="click"),
            ]
        )
        assert len(batch.events) == 2

    def test_empty_batch_rejected(self):
        with pytest.raises(ValidationError):
            EventBatch(events=[])

    def test_single_event_batch(self):
        batch = EventBatch(events=[EventCreate(event="signup")])
        assert len(batch.events) == 1


class TestUserRegister:
    def test_valid(self):
        user = UserRegister(email="test@example.com", password="securepass123")
        assert user.email == "test@example.com"

    def test_email_lowercased(self):
        user = UserRegister(email="Test@EXAMPLE.com", password="securepass123")
        assert user.email == "test@example.com"

    def test_invalid_email(self):
        with pytest.raises(ValidationError):
            UserRegister(email="notanemail", password="securepass123")

    def test_short_password_rejected(self):
        with pytest.raises(ValidationError):
            UserRegister(email="test@example.com", password="short")

    def test_short_email_rejected(self):
        with pytest.raises(ValidationError):
            UserRegister(email="ab", password="securepass123")


class TestProjectCreate:
    def test_valid(self):
        project = ProjectCreate(name="My Analytics")
        assert project.name == "My Analytics"

    def test_empty_name_rejected(self):
        with pytest.raises(ValidationError):
            ProjectCreate(name="")

    def test_blank_name_rejected(self):
        with pytest.raises(ValidationError):
            ProjectCreate(name="   ")
