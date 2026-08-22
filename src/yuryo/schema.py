"""出力スキーマと、元データの列名を正規化するためのマッピング."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any

# 有料老人ホームの類型。介護保険の「特定施設入居者生活介護」の指定を受けたものが
# 一般に「介護付有料老人ホーム」と呼ばれる。
TYPE_CARE = "介護付"
TYPE_RESIDENTIAL = "住宅型"
TYPE_HEALTH = "健康型"
TYPE_UNKNOWN = "不明"

# 施設が有料老人ホームかどうかを判定するときに探すキーワード。
FACILITY_KEYWORDS = (
    "有料老人ホーム",
    "特定施設入居者生活介護",
    "地域密着型特定施設入居者生活介護",
)


@dataclass
class Facility:
    """正規化後の 1 施設分のレコード."""

    jigyosho_no: str = ""      # 事業所番号（10桁）
    name: str = ""             # 施設名・事業所名
    kana: str = ""             # 施設名かな
    home_type: str = TYPE_UNKNOWN  # 介護付 / 住宅型 / 健康型 / 不明
    service_name: str = ""     # 元データ上のサービス種別名
    postal_code: str = ""
    prefecture: str = ""
    city: str = ""
    address: str = ""
    tel: str = ""
    fax: str = ""
    url: str = ""
    operator: str = ""         # 事業者（法人）名
    capacity: str = ""         # 定員
    opened_on: str = ""        # 開設年月日
    latitude: str = ""
    longitude: str = ""
    source: str = ""           # 取得元 URL
    retrieved_at: str = ""     # 取得日 (YYYY-MM-DD)
    extra: dict[str, str] = field(default_factory=dict)

    def key(self) -> tuple[str, str]:
        """重複判定用のキー。事業所番号があればそれを優先する."""
        if self.jigyosho_no:
            return ("no", self.jigyosho_no)
        return ("name+addr", f"{_squeeze(self.name)}|{_squeeze(self.address)}")

    def to_row(self) -> dict[str, Any]:
        row = asdict(self)
        row.pop("extra")
        return row


COLUMNS: list[str] = [f.name for f in fields(Facility) if f.name != "extra"]

# 元データの列名 → 正規化後のフィールド名。
# 自治体ごとに列名が揺れるため、部分一致で判定する（先に書いたものが優先）。
HEADER_PATTERNS: list[tuple[str, tuple[str, ...]]] = [
    ("jigyosho_no", ("事業所番号", "事業所コード", "介護保険事業所番号", "施設番号")),
    ("kana", ("事業所名カナ", "事業所名かな", "名称カナ", "施設名カナ", "フリガナ", "ふりがな")),
    ("name", ("事業所名", "施設名", "事業所の名称", "施設の名称", "ホーム名", "名称")),
    ("service_name", ("サービス種別", "サービスの種類", "サービス名", "施設類型", "類型", "種別")),
    ("postal_code", ("郵便番号", "〒")),
    ("prefecture", ("都道府県", "県名")),
    ("city", ("市区町村", "市町村", "所在市区町村")),
    ("address", ("所在地", "住所", "事業所所在地", "施設所在地")),
    ("tel", ("電話番号", "TEL", "連絡先電話")),
    ("fax", ("FAX", "ＦＡＸ", "ファクシミリ")),
    ("url", ("ホームページ", "URL", "ＵＲＬ", "ＨＰ")),
    ("operator", ("法人名", "事業者名", "設置者", "運営法人", "開設者")),
    ("capacity", ("定員", "入居定員", "利用定員")),
    ("opened_on", ("開設年月日", "指定年月日", "開設日", "運営開始")),
    ("latitude", ("緯度",)),
    ("longitude", ("経度",)),
]


def _squeeze(value: str) -> str:
    return "".join(value.split())


def match_field(header: str) -> str | None:
    """CSV のヘッダ名から、対応する正規化フィールド名を返す（該当なしは None）."""
    normalized = _squeeze(header)
    if not normalized:
        return None
    for target, patterns in HEADER_PATTERNS:
        for pattern in patterns:
            if pattern in normalized:
                return target
    return None


def classify_home_type(*texts: str) -> str:
    """施設名やサービス種別名から有料老人ホームの類型を推定する."""
    blob = _squeeze(" ".join(t for t in texts if t))
    if "介護付" in blob or "特定施設入居者生活介護" in blob:
        return TYPE_CARE
    if "住宅型" in blob:
        return TYPE_RESIDENTIAL
    if "健康型" in blob:
        return TYPE_HEALTH
    return TYPE_UNKNOWN


def looks_like_yuryo_home(*texts: str) -> bool:
    """有料老人ホーム（介護付を含む）に該当しそうな行かどうか."""
    blob = _squeeze(" ".join(t for t in texts if t))
    return any(keyword in blob for keyword in FACILITY_KEYWORDS)
