import csv
import io
import json
import logging
import os
import re
import secrets
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from PIL import Image, ImageOps
from pydantic import ValidationError

from database.connection import SessionLocal
from database.models import Master, Photo, Restaurant

from . import messages as msg
from .schemas import (
    AdminVerify,
    AutofillRequest,
    MasterCreate,
    PhotoReorder,
    RestaurantCreate,
    RestaurantUpdate,
)

logger = logging.getLogger(__name__)

THUMBNAIL_SIZE = (300, 300)
PER_PAGE = 50
GEMINI_MODEL = "gemini-3.5-flash"


ORDER_COLUMNS = {
    "created_at_desc": Restaurant.created_at.desc(),
    "name_asc": Restaurant.name.asc(),
    "rating_desc": Restaurant.rating_overall.desc().nullslast(),
    "visit_date_desc": Restaurant.visit_date.desc().nullslast(),
}


def _get_db():
    return SessionLocal()


def _error(message: str, status: int = 400, details: dict | None = None):
    body = {"error": message}
    if details:
        body["details"] = details
    return JsonResponse(body, status=status)


def _validation_error(request, e: ValidationError, message: str):
    # JSON として壊れた入力では loc が空になる
    details = {str(err["loc"][-1] if err["loc"] else "body"): err["msg"] for err in e.errors()}
    logger.warning(
        "validation error: %s %s body=%r details=%s",
        request.method,
        request.path,
        request.body[:500],
        details,
    )
    return _error(message, details=details)


def _open_upright(image_bytes: bytes) -> Image.Image:
    """画像を開き、EXIF に記録された向きを画素に反映して返す。

    スマートフォンの写真は向きを EXIF だけに持つことがあり、保存し直すとそれが失われるため。
    """
    return ImageOps.exif_transpose(Image.open(io.BytesIO(image_bytes)))


def _to_rgb(img: Image.Image) -> Image.Image:
    if img.mode in ("RGBA", "P", "LA"):
        return img.convert("RGB")
    return img


def _make_thumbnail(image_bytes: bytes) -> bytes:
    img = _to_rgb(_open_upright(image_bytes))
    img.thumbnail(THUMBNAIL_SIZE)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _image_mime_type(image_bytes: bytes) -> str:
    img = Image.open(io.BytesIO(image_bytes))
    # MPO は複数の画像を含む JPEG。image/mpo では表示できないブラウザーがある
    if img.format == "MPO":
        return "image/jpeg"
    return img.get_format_mimetype() or "application/octet-stream"


def _apply_filters(query, params):
    keyword = params.get("keyword", "").strip()
    if keyword:
        query = query.filter(
            Restaurant.name.icontains(keyword, autoescape=True)
            | Restaurant.nearest_station.icontains(keyword, autoescape=True)
            | Restaurant.visit_date.icontains(keyword, autoescape=True)
        )
    genre_id = params.get("genre_id")
    if genre_id and genre_id.isdecimal():
        query = query.filter(Restaurant.genre_id == int(genre_id))
    scene = params.get("scene")
    if scene:
        query = query.filter(Restaurant.scene == scene)
    return query


def _apply_order(query, order: str):
    column = ORDER_COLUMNS.get(order, ORDER_COLUMNS["created_at_desc"])
    # 同じ値どうしの順が毎回変わると、ページの間で重複や抜けが出るため、最後は id で決める
    return query.order_by(column, Restaurant.id.desc())


def _genre_exists(db, genre_id: int | None) -> bool:
    """保存できるジャンルか。未設定も可とする。

    削除済みのジャンルも可とする。それを使っている店を、画面から保存できなくなるため。
    """
    if genre_id is None:
        return True
    query = db.query(Master.id).filter(Master.id == genre_id, Master.category == "genre")
    return query.first() is not None


def _maybe_float(v) -> float | None:
    return float(v) if v is not None else None


def _serialize_restaurant(r: Restaurant, include_thumb: bool = True) -> dict:
    active_photos = [p for p in r.photos if p.deleted_at is None]
    # URL は、API の場所を知っているフロントエンドが組み立てる
    thumbnail_photo = active_photos[0] if include_thumb and active_photos else None
    return {
        "id": r.id,
        "name": r.name,
        "nearest_station": r.nearest_station,
        "genre_id": r.genre_id,
        "genre_name": r.genre.value if r.genre else None,
        "scene": r.scene,
        "stars": r.stars,
        "rating_overall": _maybe_float(r.rating_overall),
        "is_overall_from_tabelog": r.is_overall_from_tabelog,
        "rating_food": _maybe_float(r.rating_food),
        "rating_service": _maybe_float(r.rating_service),
        "rating_atmosphere": _maybe_float(r.rating_atmosphere),
        "rating_cost_performance": _maybe_float(r.rating_cost_performance),
        "rating_drinks": _maybe_float(r.rating_drinks),
        "visit_date": r.visit_date,
        "review_comment": r.review_comment,
        "notes": r.notes,
        "tabelog_id": r.tabelog_id,
        "prefecture": r.prefecture,
        "address": r.address,
        "phone": r.phone,
        "business_hours": r.business_hours,
        "regular_holiday": r.regular_holiday,
        "thumbnail_photo_id": thumbnail_photo.id if thumbnail_photo else None,
        "thumbnail_rotation": thumbnail_photo.rotation if thumbnail_photo else 0,
        "photo_count": len(active_photos),
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


@csrf_exempt
@require_http_methods(["GET", "POST"])
def restaurant_list(request):
    db = _get_db()
    try:
        if request.method == "GET":
            try:
                page = int(request.GET.get("page", 1))
            except ValueError:
                return _error(msg.ERR_INVALID_REQUEST)

            query = db.query(Restaurant).filter(Restaurant.deleted_at.is_(None))
            query = _apply_filters(query, request.GET)
            total = query.count()
            max_page = max(1, (total + PER_PAGE - 1) // PER_PAGE)
            page = min(max(1, page), max_page)
            query = _apply_order(query, request.GET.get("order", ""))
            restaurants = query.offset((page - 1) * PER_PAGE).limit(PER_PAGE).all()

            return JsonResponse(
                {
                    "total": total,
                    "page": page,
                    "per_page": PER_PAGE,
                    "items": [_serialize_restaurant(r) for r in restaurants],
                }
            )

        # POST
        try:
            data = RestaurantCreate.model_validate_json(request.body)
        except ValidationError as e:
            return _validation_error(request, e, msg.ERR_INVALID_INPUT)

        if not _genre_exists(db, data.genre_id):
            return _error(msg.ERR_INVALID_INPUT, details={"genre_id": msg.ERR_GENRE_NOT_FOUND})

        restaurant = Restaurant(**data.model_dump())
        db.add(restaurant)
        db.commit()
        db.refresh(restaurant)
        logger.info("restaurant created id=%d name=%r", restaurant.id, restaurant.name)
        return JsonResponse(_serialize_restaurant(restaurant), status=201)
    except Exception:
        logger.exception("%s %s", request.method, request.path)
        db.rollback()
        return _error(msg.ERR_SERVER, 500)
    finally:
        db.close()


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
def restaurant_detail(request, pk: int):
    db = _get_db()
    try:
        restaurant = (
            db.query(Restaurant)
            .filter(Restaurant.id == pk, Restaurant.deleted_at.is_(None))
            .first()
        )
        if not restaurant:
            return _error(msg.ERR_RESTAURANT_NOT_FOUND, 404)

        if request.method == "GET":
            data = _serialize_restaurant(restaurant)
            data["photos"] = [
                {"id": p.id, "sort_order": p.sort_order, "rotation": p.rotation}
                for p in restaurant.photos
                if p.deleted_at is None
            ]
            return JsonResponse(data)

        if request.method == "PUT":
            try:
                patch = RestaurantUpdate.model_validate_json(request.body)
            except ValidationError as e:
                return _validation_error(request, e, msg.ERR_INVALID_INPUT)
            updates = patch.model_dump(exclude_unset=True)
            if not _genre_exists(db, updates.get("genre_id")):
                return _error(msg.ERR_INVALID_INPUT, details={"genre_id": msg.ERR_GENRE_NOT_FOUND})
            for field, value in updates.items():
                setattr(restaurant, field, value)
            restaurant.updated_at = datetime.utcnow()
            db.commit()
            db.refresh(restaurant)
            logger.info("restaurant updated id=%d fields=%s", pk, list(updates.keys()))
            return JsonResponse(_serialize_restaurant(restaurant))

        # DELETE
        restaurant.deleted_at = datetime.utcnow()
        db.commit()
        logger.info("restaurant deleted id=%d", pk)
        return JsonResponse({"ok": True})
    except Exception:
        logger.exception("%s %s", request.method, request.path)
        db.rollback()
        return _error(msg.ERR_SERVER, 500)
    finally:
        db.close()


def _to_jst_date(utc: datetime | None) -> str:
    """DB の日時(UTC、時差の情報なし)を日本時間の日付にする。"""
    if utc is None:
        return ""
    return utc.replace(tzinfo=UTC).astimezone(ZoneInfo("Asia/Tokyo")).strftime("%Y-%m-%d")


@require_http_methods(["GET"])
def restaurant_export(request):
    db = _get_db()
    try:
        query = db.query(Restaurant).filter(Restaurant.deleted_at.is_(None))
        query = _apply_filters(query, request.GET)
        restaurants = _apply_order(query, "created_at_desc").all()
        fmt = request.GET.get("format", "csv")

        if fmt == "json":
            data = [_serialize_restaurant(r, include_thumb=False) for r in restaurants]
            response = HttpResponse(
                json.dumps(data, ensure_ascii=False, indent=2),
                content_type="application/json; charset=utf-8",
            )
            response["Content-Disposition"] = 'attachment; filename="restaurants.json"'
            return response

        # CSV
        output = io.StringIO()
        writer = csv.writer(output)
        headers = [
            "ID",
            "名前",
            "最寄り駅",
            "ジャンル",
            "利用シーン",
            "星",
            "総合",
            "料理",
            "サービス",
            "雰囲気",
            "CP",
            "酒",
            "訪問日",
            "コメント",
            "備考",
            "登録日",
        ]
        writer.writerow(headers)
        for r in restaurants:
            writer.writerow(
                [
                    r.id,
                    r.name,
                    r.nearest_station or "",
                    r.genre.value if r.genre else "",
                    r.scene or "",
                    r.stars or "",
                    r.rating_overall or "",
                    r.rating_food or "",
                    r.rating_service or "",
                    r.rating_atmosphere or "",
                    r.rating_cost_performance or "",
                    r.rating_drinks or "",
                    r.visit_date or "",
                    r.review_comment or "",
                    r.notes or "",
                    _to_jst_date(r.created_at),
                ]
            )
        response = HttpResponse(
            "\ufeff" + output.getvalue(),
            content_type="text/csv; charset=utf-8-sig",
        )
        response["Content-Disposition"] = 'attachment; filename="restaurants.csv"'
        return response
    except Exception:
        logger.exception("%s %s", request.method, request.path)
        return _error(msg.ERR_SERVER, 500)
    finally:
        db.close()


@csrf_exempt
@require_http_methods(["POST"])
def photo_upload(request):
    db = _get_db()
    try:
        restaurant_id = request.POST.get("restaurant_id")
        if not restaurant_id or not restaurant_id.isdecimal():
            return _error(msg.ERR_PHOTO_RESTAURANT_ID)
        restaurant_id = int(restaurant_id)

        restaurant = (
            db.query(Restaurant)
            .filter(Restaurant.id == restaurant_id, Restaurant.deleted_at.is_(None))
            .first()
        )
        if not restaurant:
            return _error(msg.ERR_RESTAURANT_NOT_FOUND, 404)

        file = request.FILES.get("photo")
        if not file:
            return _error(msg.ERR_PHOTO_FILE_REQUIRED)

        image_bytes = file.read()
        try:
            img = Image.open(io.BytesIO(image_bytes))
            img.verify()
            # 途中で切れた JPEG は verify を通り、画素を読み込むここで初めて失敗する
            thumbnail_bytes = _make_thumbnail(image_bytes)
        except Exception as e:
            logger.warning("%s %s 無効な画像ファイル: %s", request.method, request.path, e)
            return _error(msg.ERR_PHOTO_INVALID_FILE)

        next_sort_order = (
            db.query(Photo)
            .filter(
                Photo.restaurant_id == restaurant_id,
                Photo.deleted_at.is_(None),
            )
            .count()
        )

        photo_obj = Photo(
            restaurant_id=restaurant_id,
            image_data=image_bytes,
            thumbnail_data=thumbnail_bytes,
            sort_order=next_sort_order,
        )
        db.add(photo_obj)
        db.commit()
        db.refresh(photo_obj)
        return JsonResponse({"id": photo_obj.id, "sort_order": photo_obj.sort_order}, status=201)
    except Exception:
        logger.exception("%s %s", request.method, request.path)
        db.rollback()
        return _error(msg.ERR_SERVER, 500)
    finally:
        db.close()


@csrf_exempt
@require_http_methods(["GET", "DELETE"])
def photo_detail(request, pk: int):
    db = _get_db()
    try:
        photo = db.query(Photo).filter(Photo.id == pk, Photo.deleted_at.is_(None)).first()
        if not photo:
            return _error(msg.ERR_PHOTO_NOT_FOUND, 404)

        if request.method == "DELETE":
            photo.deleted_at = datetime.utcnow()
            db.commit()
            return JsonResponse({"ok": True})

        return HttpResponse(photo.image_data, content_type=_image_mime_type(photo.image_data))
    except Exception:
        logger.exception("%s %s", request.method, request.path)
        db.rollback()
        return _error(msg.ERR_SERVER, 500)
    finally:
        db.close()


@require_http_methods(["GET"])
def photo_thumbnail(request, pk: int):
    db = _get_db()
    try:
        photo = db.query(Photo).filter(Photo.id == pk, Photo.deleted_at.is_(None)).first()
        if not photo:
            return _error(msg.ERR_PHOTO_NOT_FOUND, 404)
        return HttpResponse(photo.thumbnail_data, content_type="image/jpeg")
    except Exception:
        logger.exception("%s %s", request.method, request.path)
        return _error(msg.ERR_SERVER, 500)
    finally:
        db.close()


@csrf_exempt
@require_http_methods(["PUT"])
def photo_rotate(request, pk: int):
    """現在保存されている画像を時計回りに90度回転して保存する。"""
    db = _get_db()
    try:
        photo = db.query(Photo).filter(Photo.id == pk, Photo.deleted_at.is_(None)).first()
        if not photo:
            return _error(msg.ERR_PHOTO_NOT_FOUND, 404)

        img = _to_rgb(_open_upright(photo.image_data))
        rotated = img.rotate(-90, expand=True)
        buf = io.BytesIO()
        rotated.save(buf, format="JPEG", quality=95)
        image_bytes = buf.getvalue()

        photo.image_data = image_bytes
        photo.thumbnail_data = _make_thumbnail(image_bytes)
        photo.rotation = (photo.rotation + 90) % 360
        db.commit()
        return JsonResponse({"ok": True, "rotation": photo.rotation})
    except Exception:
        logger.exception("%s %s", request.method, request.path)
        db.rollback()
        return _error(msg.ERR_SERVER, 500)
    finally:
        db.close()


@csrf_exempt
@require_http_methods(["PUT"])
def photo_reorder(request):
    db = _get_db()
    try:
        try:
            data = PhotoReorder.model_validate_json(request.body)
        except ValidationError as e:
            return _validation_error(request, e, msg.ERR_PHOTO_IDS_INVALID)

        for i, photo_id in enumerate(data.photo_ids):
            db.query(Photo).filter(
                Photo.id == photo_id,
                Photo.deleted_at.is_(None),
            ).update({"sort_order": i})
        db.commit()
        return JsonResponse({"ok": True})
    except Exception:
        logger.exception("%s %s", request.method, request.path)
        db.rollback()
        return _error(msg.ERR_SERVER, 500)
    finally:
        db.close()


@csrf_exempt
@require_http_methods(["GET", "POST"])
def master_list(request):
    db = _get_db()
    try:
        if request.method == "GET":
            category = request.GET.get("category")
            query = db.query(Master).filter(Master.deleted_at.is_(None))
            if category:
                query = query.filter(Master.category == category)
            masters = query.order_by(Master.sort_order).all()
            return JsonResponse(
                {
                    "items": [
                        {
                            "id": m.id,
                            "category": m.category,
                            "value": m.value,
                            "sort_order": m.sort_order,
                        }
                        for m in masters
                    ]
                }
            )

        try:
            data = MasterCreate.model_validate_json(request.body)
        except ValidationError as e:
            return _validation_error(request, e, msg.ERR_INVALID_INPUT)
        master = Master(**data.model_dump())
        db.add(master)
        db.commit()
        db.refresh(master)
        return JsonResponse(
            {"id": master.id, "category": master.category, "value": master.value}, status=201
        )
    except Exception:
        logger.exception("%s %s", request.method, request.path)
        db.rollback()
        return _error(msg.ERR_SERVER, 500)
    finally:
        db.close()


@csrf_exempt
@require_http_methods(["DELETE"])
def master_detail(request, pk: int):
    db = _get_db()
    try:
        master = db.query(Master).filter(Master.id == pk, Master.deleted_at.is_(None)).first()
        if not master:
            return _error(msg.ERR_MASTER_NOT_FOUND, 404)
        master.deleted_at = datetime.utcnow()
        db.commit()
        return JsonResponse({"ok": True})
    except Exception:
        logger.exception("%s %s", request.method, request.path)
        db.rollback()
        return _error(msg.ERR_SERVER, 500)
    finally:
        db.close()


@csrf_exempt
@require_http_methods(["POST"])
def admin_verify(request):
    try:
        data = AdminVerify.model_validate_json(request.body)
    except ValidationError as e:
        logger.warning("validation error: POST %s err=%s", request.path, e)
        return _error(msg.ERR_ADMIN_PASSWORD_WRONG)

    admin_password = os.environ.get("ADMIN_PASSWORD", "")
    if not admin_password:
        return _error(msg.ERR_ADMIN_PASSWORD_NOT_SET, 500)

    # タイミング攻撃を避けるため定数時間比較を使う。
    # 日本語などを含む文字列は比較できず例外になるため、バイト列にして渡す
    if secrets.compare_digest(data.password.encode(), admin_password.encode()):
        return JsonResponse({"ok": True})
    return JsonResponse({"ok": False, "error": "パスワードが違います"}, status=401)


def _visit_month(visit_date: str | None) -> int | None:
    """ "2026/05/01" なら 5。月が無い、または読み取れない訪問日は None。"""
    parts = (visit_date or "").split("/")
    if len(parts) < 2 or not parts[1].isdecimal():
        return None
    month = int(parts[1])
    return month if 1 <= month <= 12 else None


@require_http_methods(["GET"])
def restaurant_stats(request):
    db = _get_db()
    try:
        x_axis = request.GET.get("x_axis", "genre")
        y_axis = request.GET.get("y_axis", "count")

        VALID_X = {"genre", "scene", "stars", "visit_year", "visit_month", "prefecture"}
        VALID_Y = {"count", "rating_avg", "rating_sum"}
        if x_axis not in VALID_X or y_axis not in VALID_Y:
            return _error(msg.ERR_INVALID_PARAMS)

        restaurants = db.query(Restaurant).filter(Restaurant.deleted_at.is_(None)).all()

        groups: dict[str, list] = {}

        for r in restaurants:
            if x_axis == "genre":
                label = r.genre.value if r.genre else "未設定"
            elif x_axis == "scene":
                label = r.scene if r.scene else "未設定"
            elif x_axis == "stars":
                label = str(r.stars) if r.stars is not None else "未設定"
            elif x_axis == "visit_year":
                label = r.visit_date[:4] if r.visit_date and len(r.visit_date) >= 4 else "未設定"
            elif x_axis == "visit_month":
                month = _visit_month(r.visit_date)
                label = f"{month}月" if month else "未設定"
            else:  # prefecture
                label = r.prefecture if r.prefecture else "その他"

            if label not in groups:
                groups[label] = []

            if y_axis == "count":
                groups[label].append(1)
            elif r.rating_overall is not None:
                groups[label].append(float(r.rating_overall))

        data = []
        for label, values in groups.items():
            if y_axis == "rating_avg" and not values:
                continue  # 評価が 1 件も無いと平均を出せず、0 では最低の評価に見えるため
            if y_axis == "count":
                val = float(len(values))
            elif y_axis == "rating_avg":
                val = round(sum(values) / len(values), 2)
            else:  # rating_sum
                val = round(sum(values), 1)
            data.append({"label": label, "value": val})

        if x_axis == "stars":
            data.sort(key=lambda x: int(x["label"]) if x["label"].isdecimal() else 99)
        elif x_axis == "visit_year":
            data.sort(key=lambda x: x["label"])
        elif x_axis == "visit_month":
            # 文字列順では「10月」が「1月」より前に来る
            data.sort(key=lambda x: 99 if x["label"] == "未設定" else int(x["label"][:-1]))
        else:
            data.sort(key=lambda x: -x["value"])

        return JsonResponse({"x_axis": x_axis, "y_axis": y_axis, "data": data})
    except Exception:
        logger.exception("%s %s", request.method, request.path)
        return _error(msg.ERR_SERVER, 500)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Autofill helpers
# ---------------------------------------------------------------------------


def _brave_search(query: str, api_key: str) -> str:
    params = urllib.parse.urlencode({"q": query, "count": 5})
    url = f"https://api.search.brave.com/res/v1/web/search?{params}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "X-Subscription-Token": api_key,
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    snippets = []
    for item in data.get("web", {}).get("results", []):
        snippets.append(
            f"タイトル: {item.get('title', '')}\n"
            f"URL: {item.get('url', '')}\n"
            f"概要: {item.get('description', '')}"
        )
    return "\n\n".join(snippets[:5])


def _extract_store_info(search_text: str, name: str, api_key: str) -> dict:
    import google.generativeai as genai

    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(GEMINI_MODEL)
    prompt = (
        f"以下の検索結果から「{name}」の店舗情報を抽出してください。\n"
        "情報が見当たらない場合はnullにし、JSONのみを返してください（説明文・コードブロック不要）。\n\n"
        f"検索結果:\n{search_text}\n\n"
        "返すJSON:\n"
        '{"address": "住所またはnull", "phone": "電話番号またはnull", '
        '"business_hours": "営業時間またはnull", "regular_holiday": "定休日またはnull"}'
    )
    text = model.generate_content(prompt).text.strip()
    text = re.sub(r"^```(?:json)?\n?", "", text)
    text = re.sub(r"\n?```$", "", text)
    try:
        result = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{[^{}]*\}", text, re.DOTALL)
        result = json.loads(m.group()) if m else {}
    return {
        "address": result.get("address") or None,
        "phone": result.get("phone") or None,
        "business_hours": result.get("business_hours") or None,
        "regular_holiday": result.get("regular_holiday") or None,
    }


def _is_rate_limited(e: Exception) -> bool:
    # 「rate」だけで探すと、generateContent など無関係な語を含むエラーまで制限と誤判定する
    return re.search(r"\b429\b|quota|rate.?limit", str(e), re.IGNORECASE) is not None


@csrf_exempt
@require_http_methods(["POST"])
def restaurant_autofill(request):
    """Brave Search + Gemini で住所・電話番号・営業時間・定休日を自動補完する。"""
    try:
        data = AutofillRequest.model_validate_json(request.body)
    except ValidationError as e:
        return _validation_error(request, e, msg.ERR_INVALID_INPUT)

    name = (data.name or "").strip()
    nearest_station = (data.nearest_station or "").strip()
    if not name:
        return _error(msg.ERR_RESTAURANT_NAME_REQUIRED)

    brave_key = os.environ.get("BRAVE_API_KEY", "")
    gemini_key = os.environ.get("GEMINI_API_KEY", "")
    if not brave_key:
        return _error(msg.ERR_AUTOFILL_BRAVE_KEY_NOT_SET, 500)
    if not gemini_key:
        return _error(msg.ERR_AUTOFILL_GEMINI_KEY_NOT_SET, 500)

    query = " ".join(
        filter(None, [name, nearest_station, "住所", "電話番号", "営業時間", "定休日"])
    )
    try:
        search_text = _brave_search(query, brave_key)
    except Exception as e:
        logger.exception("autofill search name=%s", name)
        if _is_rate_limited(e):
            return _error(msg.ERR_AUTOFILL_SEARCH_RATE_LIMIT, 503)
        return _error(msg.ERR_AUTOFILL_FAILED, 500)

    try:
        info = _extract_store_info(search_text, name, gemini_key)
        return JsonResponse(info)
    except Exception as e:
        logger.exception("autofill name=%s", name)
        if _is_rate_limited(e):
            if "day" in str(e).lower():
                return _error(msg.ERR_AUTOFILL_DAILY_QUOTA, 503)
            return _error(msg.ERR_AUTOFILL_RATE_LIMIT, 503)
        return _error(msg.ERR_AUTOFILL_FAILED, 500)
