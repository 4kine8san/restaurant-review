from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

_VALID_SCENES = {"", "朝", "昼", "夜", "持ち帰り", "その他"}


_OPTIONAL_TEXT_FIELDS = (
    "nearest_station",
    "scene",
    "visit_date",
    "review_comment",
    "notes",
    "tabelog_id",
    "prefecture",
    "address",
    "phone",
    "business_hours",
    "regular_holiday",
)


class RestaurantCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    nearest_station: str | None = Field(None, max_length=100)
    genre_id: int | None = Field(None, ge=1)
    scene: str | None = Field(None, max_length=50)
    stars: int | None = Field(None, ge=1, le=5)
    rating_overall: Decimal | None = Field(None, ge=Decimal("1.0"), le=Decimal("5.0"))
    is_overall_from_tabelog: bool = False
    rating_food: Decimal | None = Field(None, ge=Decimal("1.0"), le=Decimal("5.0"))
    rating_service: Decimal | None = Field(None, ge=Decimal("1.0"), le=Decimal("5.0"))
    rating_atmosphere: Decimal | None = Field(None, ge=Decimal("1.0"), le=Decimal("5.0"))
    rating_cost_performance: Decimal | None = Field(None, ge=Decimal("1.0"), le=Decimal("5.0"))
    rating_drinks: Decimal | None = Field(None, ge=Decimal("1.0"), le=Decimal("5.0"))
    visit_date: str | None = Field(None, max_length=20)
    review_comment: str | None = Field(None, max_length=5000)
    notes: str | None = Field(None, max_length=2000)
    tabelog_id: str | None = Field(None, max_length=20)
    prefecture: str | None = Field(None, max_length=50)
    address: str | None = Field(None, max_length=300)
    phone: str | None = Field(None, max_length=30)
    business_hours: str | None = Field(None, max_length=500)
    regular_holiday: str | None = Field(None, max_length=100)

    @field_validator("scene")
    @classmethod
    def scene_must_be_valid(cls, v: str | None) -> str | None:
        if v is not None and v not in _VALID_SCENES:
            raise ValueError(f"scene は {sorted(_VALID_SCENES)} のいずれかである必要があります")
        return v

    @field_validator(*_OPTIONAL_TEXT_FIELDS)
    @classmethod
    def blank_to_none(cls, v: str | None) -> str | None:
        """画面などは未入力を空文字で送るため、保存する値は null にそろえる"""
        return v if v and v.strip() else None


class RestaurantUpdate(RestaurantCreate):
    name: str | None = Field(None, min_length=1, max_length=200)

    # 検証は値が送られたときだけ動くため、省略はできる
    @field_validator("name")
    @classmethod
    def name_must_not_be_null(cls, v: str | None) -> str:
        if v is None:
            raise ValueError("name に null は指定できません")
        return v


class AutofillRequest(BaseModel):
    name: str | None = Field(None, max_length=200)
    nearest_station: str | None = Field(None, max_length=100)


class MasterCreate(BaseModel):
    category: str = Field(..., max_length=50)
    value: str = Field(..., max_length=100)
    sort_order: int = Field(0, ge=0)


class AdminVerify(BaseModel):
    password: str = Field(..., max_length=200)


class PhotoReorder(BaseModel):
    photo_ids: list[int] = Field(..., min_length=1)
