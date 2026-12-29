from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StopInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stop_id: str = Field(min_length=1, max_length=64)
    location_id: str = Field(min_length=1, max_length=32)
    weight_kg: float = Field(ge=0, le=100000)
    volume_m3: float = Field(ge=0, le=10000)
    service_duration_min: int = Field(gt=0, le=1440)
    deadline_type: Literal["time_window", "date_only"]
    service_date: str | None = None
    earliest_service_start_datetime: str | None = None
    latest_service_finish_datetime: str | None = None

    @field_validator("stop_id", "location_id")
    @classmethod
    def strip_identifiers(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_window_fields(self):
        if self.deadline_type == "time_window":
            if not self.earliest_service_start_datetime or not self.latest_service_finish_datetime:
                raise ValueError("time_window membutuhkan earliest_service_start_datetime dan latest_service_finish_datetime")
        elif not (self.service_date or self.earliest_service_start_datetime):
            raise ValueError("date_only membutuhkan service_date")
        return self


class StressTestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    travel_time_multiplier: float = Field(default=1.0, ge=0.5, le=3.0)
    capacity_percent: float = Field(default=100.0, gt=0, le=100)
    deadline_reduction_min: int = Field(default=0, ge=0, le=180)


class OptimizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str
    stops: list[StopInput] | None = None
    enabled_vehicle_ids: list[str] = Field(default_factory=lambda: ["VEH001", "VEH002", "VEH003", "VEH004"])
    stress_test: StressTestInput = Field(default_factory=StressTestInput)
    time_limit_seconds: int = Field(default=20, ge=1, le=120)
    cost_scenario: Literal["baseline", "template", "low_75pct", "medium_100pct", "high_150pct"] = "medium_100pct"
    waiting_cost_per_min: int = Field(default=150, ge=0, le=100000)


class UploadResponse(BaseModel):
    session_id: str
    rows: int
    stops: list[StopInput]
    message: str
