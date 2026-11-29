from dataclasses import asdict, dataclass
import hashlib
import json
import re
import unicodedata


TRACKS = ("youtube_long", "youtube_shorts", "tiktok", "instagram")
TIKTOK_LEAD_CHARS = 180
TEXT_LEAD_VERSION = 1


@dataclass(frozen=True)
class Pattern:
    id: str
    family: str
    label: str
    terms: tuple[str, ...] = ()
    seconds: tuple[int, int | None] | None = None

    @property
    def source(self):
        return "duration_seconds" if self.seconds else "public_text"


CASH = r"\b(?:cash|cashflow|liquidity|working capital|bank balance|cash reserves?)\b"
BOOKS = r"\b(?:accounts? receivable|general ledger|journal entr(?:y|ies)|accruals?|balance sheet|bank statement|chart of accounts|bookkeep\w*|quickbooks|income statement|cash flow statement|invoic\w*)\b"
MAKER = r"\b(?:furniture|woodwork\w*|wood|wooden|cabinet\w*|table|workbench|dresser|chair|epoxy|resin|desk|jig|miter saw|router|chisel|lumber|table\s?saw|hand plane|sand(?:er|ing)|workshop|shop|tool\w*)\b"
PROJECT = r"\b(?:table|chair|bench|workbench|dresser|cabinet\w*|shelf|shelves|desk|jig|furniture|workshop|bookshelf|bed frame|wooden|woodwork\w*)\b"
BUILD_DELIVERABLE = (
    rf"\b(?:build\w*|built|mak(?:e|es|ing)|made|construct\w*|assembl\w*)\s+"
    rf"(?:(?!(?:at|for|from|in|of|on|out|to|with|money|profit)\b)[\w$£€,'-]+\s+){{0,5}}"
    rf"{PROJECT}(?!\s+(?:budgets?|costs?|expenses?|jobs?|plans?|pricing|quotes?)\b)"
    rf"|{PROJECT}\s+(?:build\b|from scratch\b|(?:i|we)(?:'ve)? (?:ever )?(?:built|made)\b)"
)
NEGATIVE_TURN = r"\b(?:collapse\w*|failed|bankrupt\w*|insolven\w*|went bust|went under|liquidat\w*|downfall|shut down|went wrong|lost everything|blew up|default\w*)\b"
MONEY = r"(?:(?:[$£€]|\busd\s*)\s*\d|\b\d+(?:\.\d+)?\s*(?:million|billion|dollars|pounds)\b)"
BUSINESS_CONTEXT = r"\b(?:business|company|founder|entrepreneur|startup|start-up|side hustle|shop|owner|farm|restaurant|store|saas|agency|brand|customer|sales|revenue|profit|margin|income|earn\w*)\b"
BUSINESS = rf"(?:{BUSINESS_CONTEXT}|\b(?:bought|sold)\b)"
COMPARE = r"\b(?:vs\.?|versus|but|isn['’]?t|not the same|difference between|different from|doesn['’]?t mean)\b"


PATTERNS = (
    Pattern("cash_vs_book_profit", "cash_flow", "账上收益与手头现金的对照",
            (CASH, r"\b(?:profit\w*|revenue|accruals?|income|sales)\b", COMPARE)),
    Pattern("statements_as_tools", "cash_flow", "把财务报表当成一项读账工具",
            (r"\b(?:cash[- ]flow statement|income statement|balance sheet|p\s*&\s*l|profit(?: and |\s*&\s*)loss)\b",)),
    Pattern("cash_due_before_cash_in", "cash_flow", "客户回款晚于付款义务",
            (r"\b(?:net\s*-?\s*\d{2,3}|late payment\w*|unpaid invoice\w*|slow[- ]pay\w*|paid late|payment terms|payment delay\w*|days sales outstanding|collect(?:ing)? (?:overdue )?invoices?|invoice financ\w*|accounts? receivable|waiting (?:to get paid|for (?:cash|payment))|pay\w* (?:comes|is) due before)\b",)),
    Pattern("payroll_pressure", "cash_flow", "工资义务遇到资金压力",
            (r"\bpayroll\b|\bpay(?:ing)? (?:your |the )?(?:staff|team|workers|employees)\b",
             r"\b(?:cash|run out|can['’]?t|cover|miss(?:ed|ing)?|due|on time|late|shortfall|overdue|enough money)\b")),
    Pattern("cash_tied_in_stock", "cash_flow", "库存或材料占用营运资金",
            (r"\b(?:inventory|materials?|unsold stock|stock sitting)\b", CASH)),
    Pattern("working_capital_math", "cash_flow", "营运资金指标或现金周转算法",
            (r"\b(?:working capital|cash conversion cycle|days inventory outstanding|days payable outstanding|days sales outstanding|inventory turnover)\b",)),
    Pattern("bookkeeping_move", "cash_flow", "能在账上执行的具体动作",
            (BOOKS, r"\b(?:reconcil\w*|record\w*|book\s+(?:an?|the)|post\w*|classif\w*|accru\w*|journaliz\w*|categor\w*|enter\w*|adjust\w*)\b")),
    Pattern("debt_meets_distress", "collapse", "债务或流动性与困局同时出现",
            (r"\b(?:debt|financing|loan\w*|liquidity|leverage|refinanc\w*|creditors?|payment default|cash crunch)\b",
             r"\b(?:default\w*|crisis|collaps\w*|bankrupt\w*|insolven\w*|bust|sink\w*|shut down|bailout|trouble|rescue\w*)\b")),
    Pattern("rise_to_reversal", "collapse", "从起势到逆转的双阶段公司故事",
            (r"\b(?:rise (?:and|&) fall|rose and fell|from (?:boom|success|the top) to (?:bust|bankruptcy|ruin)|from (?:billion\w*|million\w*|\$\d[^,?!]{0,20}) to (?:zero|bankruptcy|bust)|lost (?:it all|everything))\b",)),
    Pattern("failure_chain", "collapse", "追溯失败发生在哪一步",
            (NEGATIVE_TURN, r"\b(?:why|how|what happened|what went wrong|behind|led to|the story of)\b")),
    Pattern("named_case_breaks", "collapse", "具名公司或银行与崩溃事件",
            (r"\b(?:wirecard|carillion|greensill|ftx|enron|wework|silicon valley bank|svb|lehman|bed bath (?:and|&) beyond|red lobster|blockbuster|toys r us|evergrande|credit suisse|kodak|theranos|sears|rite aid|fedex|spirit airlines)\b",
             NEGATIVE_TURN)),
    Pattern("first_person_build", "workshop", "第一人称把一个东西做出来",
            (PROJECT, r"\b(?:i|we)\s+(?:built|made|build|make|turned|designed|crafted|finished|restored)\b")),
    Pattern("named_build_deliverable", "workshop", "明确能做出来的工件",
            (BUILD_DELIVERABLE,)),
    Pattern("makers_diagnostic_fix", "workshop", "工坊物件出问题及修复",
            (MAKER, r"\b(?:fix\w*|repair\w*|wrong|mistake\w*|fail\w*|crack\w*|warp\w*|ruin\w*|split\w*|leak\w*|save\w*)\b")),
    Pattern("material_constraint", "workshop", "用边角料、旧物或有限空间做项目",
            (MAKER, r"\b(?:scrap(?:s| wood)?|reclaimed|salvag\w*|leftover pieces|offcuts?|thrift\w*|trash|tiny shop|small workshop|small shop|no workshop)\b")),
    Pattern("resale_transformation", "workshop", "家具翻新后转售或做价",
            (MAKER, r"\b(?:flip\w*|makeover|restor\w*|refinish\w*)\b",
             r"\b(?:pric\w*|profit\w*|sell\w*|sold|bought|resale|cost\w*|paid)\b|[$£€]\s*\d")),
    Pattern("before_after_object", "workshop", "把旧物转成可见的新形态",
            (MAKER, r"\b(?:before and after|from .{1,42} to |turned .{1,50} into |makeover|new life|revamp\w*|transfor\w*)\b")),
    Pattern("owner_origin_story", "operator", "创办/买下生意的经营过程",
            (BUSINESS_CONTEXT,
             r"\b(?:(?:he|she|they|i|we) (?:built|started|bought|launched|sold)|quit (?:my|his|her|their) job|started (?:with|from|out)|first (?:customer|sale|business))\b")),
    Pattern("money_per_operating_period", "operator", "收入/经营金额给出明确时间分母",
            (BUSINESS, MONEY, r"\b(?:a|per|each|every)\s+(?:day|week|month|year)\b|/\s*(?:day|wk|week|mo(?:nth)?|yr|year)\b|\b(?:daily|weekly|monthly|annual(?:ly)?)\b")),
    Pattern("price_to_margin", "operator", "售价和成本或利润放在同一笔账",
            (r"\b(?:price\w*|charg\w*|sell\w*|sold|sales|revenue)\b", r"\b(?:cost\w*|expense\w*|outlay|margin\w*|profit\w*|break[- ]even)\b")),
    Pattern("costed_build", "operator", "工件成本/售价与金额同屏",
            (MAKER, MONEY, r"\b(?:cost\w*|paid|made|built|budget\w*|sell\w*|sold|buy|bought|charg\w*|pric\w*|profit\w*)\b")),
    Pattern("buy_or_build_choice", "operator", "买/租/造或囤货的取舍",
            (r"\b(?:buy\w*|lease\w*|rent\w*|outsource\w*|borrow\w*|stockpiling|inventory|build\w*)\b",
             r"\b(?:vs\.?|versus|instead of|worth it|should (?:i|you|we)|better to|cheaper to|or (?:buy|lease|rent|build|make|wait))\b")),
    Pattern("single_order_economics", "operator", "按订单、单件或单客户算账",
            (r"\b(?:per (?:unit|order|customer|product|job|sale|piece)|unit economics|single (?:order|sale)|one (?:order|job|customer))\b",
             r"\b(?:cash|cost\w*|pric\w*|margin\w*|profit\w*|revenue|earn\w*|bill\w*)\b")),
    Pattern("at_most_30s", "duration", "30 秒以内", seconds=(1, 30)),
    Pattern("31_to_60s", "duration", "31–60 秒", seconds=(31, 60)),
    Pattern("61_to_180s", "duration", "61–180 秒", seconds=(61, 180)),
    Pattern("5_to_18m", "duration", "5–18 分钟", seconds=(300, 1080)),
    Pattern("over_18m", "duration", "超过 18 分钟", seconds=(1081, None)),
)


def tag_fingerprint():
    definitions = {
        "patterns": [asdict(pattern) for pattern in PATTERNS],
        "tracks": TRACKS,
        "tiktok_lead_chars": TIKTOK_LEAD_CHARS,
        "text_lead_version": TEXT_LEAD_VERSION,
    }
    encoded = json.dumps(definitions, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def text_lead(track, text):
    clean = unicodedata.normalize("NFKC", text).casefold().translate(str.maketrans("–—‑’", "---'"))
    clean = " ".join(re.sub(r"(?<!\w)[#@][\w.]+", " ", clean).split())
    if track == "tiktok" and len(clean) > TIKTOK_LEAD_CHARS:
        head = clean[:TIKTOK_LEAD_CHARS]
        if re.match(r"\w", clean[TIKTOK_LEAD_CHARS]):
            head = re.sub(r"\w+$", "", head)
        clean = head.rstrip()
    return clean


def extract(track, text, duration):
    if track not in TRACKS:
        raise ValueError(f"unknown track: {track}")
    lead = text_lead(track, text)
    return {
        p.id: ((duration >= p.seconds[0] and (p.seconds[1] is None or duration <= p.seconds[1]))
               if duration is not None else None) if p.seconds else
        (all(re.search(term, lead) for term in p.terms) if lead else None)
        for p in PATTERNS
    }
