from pydantic import (
    field_validator,
    model_validator,
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
)
from app.utf16 import utf16_units
from typing import Union, Optional, Annotated, Any, Literal
from annotated_types import Len
from enum import Enum
import copy
import html
from collections import namedtuple
import json
from cmp_version import VersionString
from functools import lru_cache

from starlette.responses import Response

import re

from eng import TextFixer, Target

from app.categories import (
    get_proficiency_level,
    get_category,
    get_category_name,
    get_config_option_labels,
    map_gravity,
)

from app.privacy_filter import get_privacy_filter


class Client(BaseModel):
    name: Optional[str] = None
    version: Optional[str] = None
    # Whether the request named a client at all. Without one it still counts
    # as web-ext 0.0.0 here, but no minimum version applies to it.
    given: bool = True

    @classmethod
    def parse(cls, version: Optional[str]) -> "Client":
        given = version is not None
        if version is None:
            version = "0.0.0"

        name = "web-ext"
        if ":" in version:
            name, version = version.split(":", 1)

        return cls(name=name, version=version, given=given)


class Language(object):
    translations = {}

    def __init__(self, locale: str, translations: dict[str, dict[str, str]]):
        self.locale = locale
        self.lang = locale[0:2]
        self.gettext = None
        self.translations = translations

    def _(self, category: str, key: str) -> str:
        try:
            category_data = get_category(category)

            lang = (
                self.lang
                if key in category_data["translations"][self.lang]
                else LangType.EN
            )
            text = category_data["translations"][lang][key]
            text = self.convert_sharp_ss(text)
        except KeyError:
            text = ""

        return text

    def translate(self, key: str):
        try:
            return self.translations[key][self.lang]
        except KeyError:
            return None

    def convert_sharp_ss(self, text: str) -> str:
        if self.locale == LangVariantType.deCH:
            return self.convert_to(text, self.locale)

        return text

    @staticmethod
    def convert_to(
        text: str | list | tuple | None, locale: str | None = None
    ) -> str | list:
        if text is None or locale is None:
            return text

        if not isinstance(text, str):
            return [Language.convert_to(word, locale) for word in text]

        if locale[0:2] == LangType.EN:
            target = "uk" if locale == "en-GB" else "us"
            fixer = TextFixer(content=text, target=Target(target))
            return fixer.apply()

        if locale == LangVariantType.deCH:
            return text.replace("ß", "ss")

        return text


class MetricsType(str, Enum):
    ALL = "all"
    AUTH_COUNTS = "auth_counts"
    AUTH_HOST = "auth_host"
    CHECK_COUNTS = "check_counts"
    CHECK_HOST = "check_host"
    REPHRASE_COUNTS = "rephrase_counts"
    REPHRASE_HOST = "rephrase_host"
    WRITE_COUNTS = "write_counts"
    WRITE_HOST = "write_host"
    GUARDRAIL_INPUT_COUNTS = "guardrail_input_counts"
    GUARDRAIL_INPUT_HOST = "guardrail_input_host"
    GUARDRAIL_OUTPUT_COUNTS = "guardrail_output_counts"
    GUARDRAIL_OUTPUT_HOST = "guardrail_output_host"
    # Per served model ("unknown" when the provider did not say): how many
    # calls it answered, and how many of those were not LLM_EXPECTED_MODEL.
    LLM_SERVED_MODELS = "llm_served_models"
    LLM_MODEL_MISMATCHES = "llm_model_mismatches"
    # Per answer check (app/answer_checks.py): rephrasings it dropped.
    REPHRASE_DROPPED = "rephrase_dropped"


class LlmAccessType(str, Enum):
    """Who a deployment is willing to spend LLM tokens on."""

    # No LLM calls at all, whatever any config asks for.
    DISABLED = "disabled"
    # Anyone the request resolves to a user for, optionally narrowed to the
    # emails in `llm_allowed_users`.
    USERS = "users"
    # Anyone who can reach the API, resolved user or not.
    EVERYONE = "everyone"


class ContentType(str, Enum):
    ADVANCED = "advanced"
    VIDEO = "video"


class LangType(str, Enum):
    EN = "en"
    DE = "de"
    FR = "fr"


class BasicWordType(str, Enum):
    VERB = "v"
    ADJECTIVE = "a"
    NOUN = "n"


# https://www.notion.so/witty-works/Rule-Guidelines-432792da944141b1b4d0a01de290aa43#aac0d966bfeb4e33a5a346bba45d5ea8
class WordType(str, Enum):
    VERB = "v"
    ADJECTIVE = "a"
    ADVERB = "adv"
    NOUN = "n"
    PRONOUN = "pron"
    EMOJI = "emoji"
    CONJUNCTION = "conj"
    NUMBER = "num"
    CARDINAL = "card"
    ARTICLE = "article"


class LangWithAutoType(str, Enum):
    AUTO = "auto"
    EN = "en"
    DE = "de"
    FR = "fr"
    deDE = "de-DE"
    deCH = "de-CH"
    deAT = "de-AT"
    enUS = "en-US"
    enGB = "en-GB"
    frFR = "fr-FR"


class RuleType(str, Enum):
    DEFAULT = "default"
    PREFIX = "prefix"
    SUFFIX = "suffix"
    SUBSTRING = "substring"


class AlternativeType(str, Enum):
    DEFAULT = "default"
    PERSON_FIRST = "person_first"
    IDENTITY_FIRST = "identity_first"


class EntityType(str, Enum):
    DEFAULT = "default"
    NAME = "name"
    NON_NAME = "non_name"
    PERSON = "person"
    NON_PERSON = "non_person"
    NUMBER = "number"
    DATETIME = "datetime"


class PluralizationType(str, Enum):
    DEFAULT = "default"
    SINGULAR_ONLY = "singular_only"
    PLURAL_ONLY = "plural_only"


class RuleLabelEnum:
    DEFAULT = "default"
    NOT_FOR_PEOPLE = "not_for_people"
    BE_SPECIFIC = "be_specific"
    NAME_DISABILITY = "name_disability"
    ONLY_IF_GENDER_IDENTITY_RELEVANT = "only_if_gender_identity_relevant"
    NOT_FOR_NON_COMBAT = "not_for_non_combat"
    ASK_FOR_PREFERENCE = "ask_for_preference"
    ASK_ABOUT_TRADITIONS = "ask_about_traditions"
    ONLY_WHEN_REFERENCING_RELIGIOUS_PRACTICE = (
        "only_when_referencing_religious_practice"
    )
    DONT_USE_FOR_SUBSTANCE_USE = "dont_use_for_substance_use"
    DONT_USE_TO_DESCRIBE_QUALITY = "dont_use_to_describe_quality"
    USE_IN_TECH_ONLY = "use_in_tech_only"


class LangVariantType(str, Enum):
    deDE = "de-DE"
    deCH = "de-CH"
    deAT = "de-AT"
    enUS = "en-US"
    enGB = "en-GB"
    frFR = "fr-FR"


# Stands in for a separator where the pipeline expects one, for the Inklusivum,
# which does not have any. It must never reach a rendered suggestion; anything
# writing a gendered form in a German format goes through
# gender_format.write_slash_forms, which leaves the Inklusivum alone.
INKLUSIVUM_SEPARATOR = "DEE"


class GermanGenderEndingType(str, Enum):
    SLASH = "/in"
    SLASH_DASH = "/-in"
    UNDERSCORE = "_in"
    STAR = "*in"
    COLON = ":in"
    PARENTHESIS_DASH = "(-)"
    PARENTHESIS = "()"
    CAPITAL_LETTER = "In"
    INKLUSIVUM = "de-e"


class FrenchGenderSeparatorType(str, Enum):
    POINT_MEDIAN = "·"
    POINT_MEDIAN_S = "·s"
    POINT = "."
    POINT_S = ".s"
    SLASH = "/"
    SLASH_S = "/s"


class FrenchGenderSuffixType(str, Enum):
    """The feminine suffix of a French inclusive form, where there are two:
    the part of the feminine that differs (`utilisateur·rice`, `vendeur·se`)
    or the whole feminine suffix (`utilisateur·trice`, `vendeur·euse`)."""

    SHORT = "short"
    FULL = "full"


class GenderedRolesFormatBasicType(str, Enum):
    INCLUSIVE_GENDER = "inclusive_gender"
    BINARY_GENDER = "binary_gender"


class GenderedRolesFormatType(str, Enum):
    NONE = "none"
    BOTH = "both"
    INCLUSIVE_GENDER = "inclusive_gender"
    BINARY_GENDER = "binary_gender"


class Lemma:
    lemma: str
    words: tuple
    word_types: tuple

    def __init__(
        self,
        lemma: str,
        words: list = None,
        word_types: list = None,
    ):
        self.lemma = lemma
        if words is None:
            words = [lemma]
        self.words = words
        if word_types is None or len(word_types) == 0:
            word_types = [
                {"word_type": "", "lower_case": True, "lemmatize": True}
            ] * len(self.words)
        self.word_types = word_types

    def get_word_types(self):
        word_types = []
        if self.word_types is not None:
            for word_type in self.word_types:
                word_types.append(word_type["word_type"])

        return word_types

    def get_first_word_type(self):
        word_types = self.get_word_types()
        return word_types[0] if len(word_types) else ""


class Alternative(Lemma):
    type: Optional[AlternativeType] = AlternativeType.DEFAULT
    label: Optional[str] = None
    pluralization: Optional[PluralizationType] = PluralizationType.DEFAULT
    is_inspiration: Optional[bool] = False
    is_advanced: Optional[bool] = False
    is_collective_noun: Optional[bool] = False
    is_remove: Optional[bool] = False
    is_gendered_noun: Optional[bool] = False
    is_placeholder: Optional[bool] = False
    url: Optional[str] = None
    male_form: Optional[str] = None
    female_form: Optional[str] = None
    gender_role: Optional[GenderedRolesFormatBasicType] = None
    is_plural: Optional[bool] = None
    # Rendered in the configured gender format: from a gender pair ("sie~er"
    # is "En" in the Inklusivum) or as an Inklusivum form of its own. A
    # neutral rewording ("Arbeitsstunden") is not. Decides whether a finding
    # carries the format's logo; not part of the response.
    in_gender_format: bool = False

    def __init__(
        self,
        lemma: str,
        words: list = None,
        word_types: list = None,
        is_remove: list = False,
        is_inspiration: list = False,
        is_placeholder: list = False,
        is_advanced: list = False,
        is_collective_noun: list = False,
        is_gendered_noun: list = False,
        label: str | None = None,
        in_gender_format: bool = False,
    ):
        super().__init__(lemma, words, word_types)

        self.is_remove = is_remove
        self.is_inspiration = is_inspiration or is_placeholder
        self.is_placeholder = is_placeholder
        self.is_advanced = is_advanced
        self.is_collective_noun = is_collective_noun
        self.is_gendered_noun = is_gendered_noun
        self.label = label
        self.in_gender_format = in_gender_format

    def is_in_gender_format(self) -> bool:
        """See `in_gender_format`; a noun's inclusive form counts too."""
        return (
            self.in_gender_format
            or self.gender_role == GenderedRolesFormatType.INCLUSIVE_GENDER
        )


class ResultSource(BaseModel):
    text: str
    url: Optional[str] = None


class Article(BaseModel):
    form: Optional[str] = None
    masculine: Optional[str] = None
    feminine: Optional[str] = None
    neuter: Optional[str] = None
    plural: Optional[str] = None
    inclusive: Optional[str] = None
    inklusivum: Optional[str] = None
    fallback: Optional[str] = None

    def get_article(self, gender: str, lemma: str) -> str | None:
        match gender:
            case "masculine":
                return self.masculine
            case "neuter":
                return self.neuter
            case "feminine":
                return self.feminine
            case None:
                return self.fallback

        if lemma.endswith("in"):
            return self.feminine

        return None


class RuleDynamic(BaseModel):
    alternatives: Optional[list] = None
    false_positives: Optional[list[str]] = Field(default_factory=list)
    subcategory: Optional[str] = None
    article: Optional[Article] = None


class Rule(Lemma):
    id: str
    text_id: Optional[str]
    parent_id: Optional[int]
    lang: str
    actual_word_types: Optional[str] = None
    subcategories: Optional[list[str]] = None
    is_advanced: bool = False
    alternatives: Optional[list[Alternative]] = None
    false_positives: Optional[list[str]] = None
    case_sensitive_false_positives: Optional[list[str]] = None
    explanation: Optional[str] = None
    url: Optional[str] = None
    icon: Optional[str] = None
    icon_image: Optional[str] = None
    type: Optional[RuleType] = RuleType.DEFAULT
    label: Optional[str] = None
    label_type: Optional[str] = RuleLabelEnum.DEFAULT
    pattern: Optional[str] = None
    is_pattern_match: Optional[bool] = None
    entity_type: Optional[EntityType] = EntityType.DEFAULT
    pluralization: Optional[PluralizationType] = PluralizationType.DEFAULT
    source: Optional[ResultSource] = None
    adapt_alternatives: bool = False
    # Per-request scratch space; must be per-instance, a class-level default
    # would be shared by every rule in the process.
    dynamic: RuleDynamic

    def __init__(
        self,
        id: str,
        lang: str,
        lemma: str,
        words,
        word_types,
        subcategories=None,
        alternatives=None,
        actual_word_types=None,
    ):
        self.id = id
        self.text_id = id
        self.lang = lang
        self.dynamic = RuleDynamic()

        super().__init__(lemma, words, word_types)

        if subcategories is None:
            subcategories = []
        self.subcategories = subcategories
        if alternatives is None:
            alternatives = []

        self.alternatives = alternatives

        if actual_word_types is not None and actual_word_types != "":
            self.actual_word_types = actual_word_types.split("|")

    def get_word_types(self):
        if self.actual_word_types is not None:
            return self.actual_word_types

        return super().get_word_types()

    def reset(self):
        self.dynamic.false_positives = []
        self.dynamic.subcategory = None
        self.dynamic.article = None

    @staticmethod
    def factory(
        language: Language,
        source_map: dict[int, str],
        row: dict,
        rewrite_to: str | None = None,
    ):
        rule = Rule(
            row["id"],
            row["language"],
            row["lemma"],
            json.loads(row["lemma_json"]),
            json.loads(row["word_types_json"]),
            json.loads(row["diversity_dimension_json"]),
            None,
            row["actual_word_types"],
        )

        if rewrite_to:
            rule.lemma = Language.convert_to(rule.lemma, LangVariantType.enGB)
            rule.words = Language.convert_to(rule.words, LangVariantType.enGB)

        rule.text_id = row["text_id"]
        rule.parent_id = row["parent_id"]
        rule.pattern = row["pattern"]
        rule.is_pattern_match = row["is_pattern_match"]
        rule.label = (
            row["label"] if row["label"] else language.translate(row["label_type"])
        )
        rule.label_type = row["label_type"]
        rule.type = row["type"]
        rule.pluralization = row["pluralization"]
        rule.entity_type = row["entity_type"]
        rule.explanation = row["explanation"]
        rule.icon = row["emoji"]
        rule.url = row["url"]

        try:
            rule.source = source_map[row["source_id"]]
        except KeyError:
            pass

        return rule


class AlternativeIn(BaseModel):
    lemma: str
    word_types: Optional[list] = None
    type: Optional[str] = None
    label: Optional[str] = None
    pluralization: Optional[str] = "default"
    is_inspiration: Optional[bool] = False
    is_gendered_noun: Optional[bool] = False
    is_advanced: Optional[bool] = False
    is_collective_noun: Optional[bool] = False
    is_remove: Optional[bool] = False
    is_placeholder: Optional[bool] = False


class LemmatizationIn(BaseModel):
    text: str
    lemma: str
    word_type: str


class RuleIn(BaseModel):
    text: str
    lang: LangType
    lemma: str
    word_types: list | dict
    actual_word_types: Optional[str] = None
    subcategories: list[str]
    alternatives: Optional[list[AlternativeIn]] = Field(default_factory=list)
    false_positives: Optional[list[str]] = Field(default_factory=list)
    label: Optional[str] = None
    pattern: Optional[str] = None
    is_pattern_match: Optional[bool] = None
    type: Optional[RuleType] = RuleType.DEFAULT
    entity_type: Optional[EntityType] = EntityType.DEFAULT
    pluralization: Optional[PluralizationType] = PluralizationType.DEFAULT
    lemmatizations: Optional[list[LemmatizationIn]] = Field(default_factory=list)


# What follows the separator in a gendered noun: `Lehrer*innen`, `Kolleg*in`,
# `Angestellte*r`, `Rom*nja`, `Sinti*ze`, `Sinti*zze`. One list, so every
# pattern and set agrees.
GENDER_ENDING_PARTS = ("innen", "in", "r", "nja", "ze", "zze", "iza", "eza")
_GENDER_ENDINGS = "|".join(GENDER_ENDING_PARTS)


def _noun_form(opening: str, closing: str = "") -> re.Pattern:
    """A noun with a gender ending after `opening` (a separator, or an opening
    bracket that `closing` ends): `Lehrer*innen`, `Lehrer(innen)`."""
    return re.compile(rf"^([A-ZÄÖÜ][a-zäöüß]+){opening}({_GENDER_ENDINGS}){closing}$")


def _article_form(separator: str) -> re.Pattern:
    """An article or pronoun pair, or a word with a short ending, around
    `separator`: `die*der`, `jede*r`."""
    return re.compile(
        rf"^[A-ZÄÖÜa-zäöü][a-zäöü]{{1,6}}{separator}[A-ZÄÖÜa-zäöü][a-zäöü]{{0,6}}$"
    )


class GuardrailLimit(BaseModel):
    """When one level fails an answer: at `count` findings, at `ratio`
    findings per word checked, or at whichever of the two comes first."""

    model_config = ConfigDict(extra="forbid")

    count: Optional[Annotated[int, Field(ge=1)]] = None
    ratio: Optional[Annotated[float, Field(gt=0, le=1)]] = None

    @model_validator(mode="after")
    def has_a_limit(self) -> "GuardrailLimit":
        if self.count is None and self.ratio is None:
            raise ValueError("a limit needs a count, a ratio or both")
        return self


class GuardrailThreshold(BaseModel):
    """When the guardrail fails an answer, per level of finding. A level
    without a limit never fails it; a number `n` is `{"overall": {"count":
    n}}`. Field order is the order `failed_on` reports levels in."""

    model_config = ConfigDict(extra="forbid")

    overall: Optional[GuardrailLimit] = None
    corporate_rules: Optional[GuardrailLimit] = None
    openly_discriminating: Optional[GuardrailLimit] = None
    basic: Optional[GuardrailLimit] = None
    advanced: Optional[GuardrailLimit] = None

    @model_validator(mode="before")
    @classmethod
    def from_number(cls, data):
        if isinstance(data, int) and not isinstance(data, bool):
            return {"overall": {"count": data}}
        return data

    @classmethod
    def parse(cls, value) -> "GuardrailThreshold":
        return cls.model_validate(value)


# The most entries a list in a config may have: more than there are
# categories (about 130) or addons.
CONFIG_LIST_MAX_LENGTH = 500


class Config(BaseModel):
    store_context: bool = True
    llm_alternatives: bool = False
    # Set by the API, never by a request: a model rewrites the text with the
    # alternatives (the guardrail's reask), so an alternative that needs a
    # rewrite stays a suggestion (UNFIXED_ALTERNATIVES_AS_INSPIRATION).
    _rewritten_by_a_model: bool = PrivateAttr(default=False)
    # A privacy option for clients: send a field's text only once the user
    # has confirmed that field. The API cannot know about fields and does not
    # enforce it; it carries the setting, forced where a synced config forces
    # it.
    confirm_before_checking: bool = False
    addons: Optional[Annotated[list[str], Len(max_length=CONFIG_LIST_MAX_LENGTH)]] = (
        None
    )
    primary_language: Optional[LangVariantType] = None
    preferred_languages: list = [
        LangWithAutoType.EN,
        LangWithAutoType.DE,
        LangWithAutoType.FR,
    ]
    _supported_langs = [
        LangType.DE,
        LangType.EN,
        LangType.FR,
    ]
    preferred_variants: list = [
        LangWithAutoType.enUS,
        LangWithAutoType.deDE,
        LangWithAutoType.frFR,
    ]
    _supported_locales = [
        LangWithAutoType.deDE,
        LangWithAutoType.deCH,
        LangWithAutoType.deAT,
        LangWithAutoType.enUS,
        LangWithAutoType.enGB,
        LangWithAutoType.frFR,
    ]
    german_gender_ending: GermanGenderEndingType = GermanGenderEndingType.STAR
    _gendereddenom_ending = {
        GermanGenderEndingType.STAR: _noun_form(r"\*"),
        GermanGenderEndingType.UNDERSCORE: _noun_form("_"),
        GermanGenderEndingType.COLON: _noun_form(":"),
        GermanGenderEndingType.SLASH: _noun_form("/"),
        GermanGenderEndingType.SLASH_DASH: _noun_form("/-"),
        GermanGenderEndingType.CAPITAL_LETTER: re.compile(
            r"^([A-ZÄÖÜ][a-zäöüß]+)(In(nen)?|R|Nja|Ze|Zze)$"
        ),
        GermanGenderEndingType.PARENTHESIS_DASH: _noun_form(r"\(-", r"\)"),
        GermanGenderEndingType.PARENTHESIS: _noun_form(r"\(", r"\)"),
        # The Inklusivum has no entry here on purpose: its nouns are not marked
        # by a separator but by a declension ending that is indistinguishable by
        # shape from ordinary nouns ("Liebe", "Woche"). Detecting it needs a
        # lexicon lookup against known gendered pairs, not a suffix pattern.
    }
    # Article and pronoun forms, `die*der` as well as `jede*r` or a sentence
    # opening `Ein*e`; whether one really is an article is decided against the
    # article table (app/gender_format.py), not by this shape.
    _gendereddenom_ending_article = {
        GermanGenderEndingType.STAR: _article_form(r"\*"),
        GermanGenderEndingType.UNDERSCORE: _article_form("_"),
        GermanGenderEndingType.COLON: _article_form(":"),
        GermanGenderEndingType.SLASH: _article_form("/"),
        GermanGenderEndingType.SLASH_DASH: _article_form("/-?"),
        GermanGenderEndingType.CAPITAL_LETTER: _article_form("/"),
        GermanGenderEndingType.PARENTHESIS: re.compile(
            r"^[A-ZÄÖÜa-zäöü][a-zäöü]{1,6}\([a-zäöü]{1,7}\)$"
        ),
        GermanGenderEndingType.PARENTHESIS_DASH: re.compile(
            r"^[A-ZÄÖÜa-zäöü][a-zäöü]{1,6}\(-[a-zäöü]{1,7}\)$"
        ),
    }
    _gendereddenom_ending_word_type = {
        GermanGenderEndingType.STAR: (0, 0, "*"),
        GermanGenderEndingType.UNDERSCORE: (0, 0, "_"),
        GermanGenderEndingType.COLON: (0, 0, ":"),
        GermanGenderEndingType.SLASH: (-1, 2, "/"),
        GermanGenderEndingType.SLASH_DASH: (0, 0, "/"),
        GermanGenderEndingType.PARENTHESIS_DASH: (-1, 2, ")"),
        GermanGenderEndingType.PARENTHESIS: (-1, 4, "("),
        GermanGenderEndingType.CAPITAL_LETTER: (0, 0, "I"),
    }
    french_gender_separator: FrenchGenderSeparatorType = (
        FrenchGenderSeparatorType.POINT_MEDIAN
    )
    french_gender_suffix: FrenchGenderSuffixType = FrenchGenderSuffixType.SHORT

    disabled_categories: list = Field(
        default_factory=list, max_length=CONFIG_LIST_MAX_LENGTH
    )
    gendered_roles_format: GenderedRolesFormatType = GenderedRolesFormatType.BOTH
    show_inspiration_alternatives: bool = False
    alternatives_max_count: Optional[int] = None
    # The guardrail's policy, so that a key's config can fix it: when an
    # answer fails (None: at the first finding with alternatives), and for
    # LiteLLM what a failing answer becomes and whether the note explains.
    guardrail_threshold: Optional[GuardrailThreshold] = None
    guardrail_on_fail: Literal["annotate", "block"] = "annotate"
    guardrail_explain: bool = True

    def get_gender_separators_from_config(self, lang: LangType):
        return Config.get_gender_separators(self.get_gender_separator(lang))

    def get_gender_separator(self, lang: LangType):
        if lang == LangType.EN:
            return None

        return (
            self.german_gender_ending
            if lang == LangType.DE
            else self.french_gender_separator
        )

    @staticmethod
    def field_options(*names: str) -> dict:
        """The accepted values and the default, for enum-typed config fields.

        Read off the model rather than listed out, so a new member of one of
        those enums cannot be forgotten here.
        """
        options = {}
        for name in names:
            field = Config.model_fields[name]
            default = field.default

            options[name] = {
                "values": [member.value for member in field.annotation],
                "default": default.value if isinstance(default, Enum) else default,
            }

        return options

    @staticmethod
    def gendered_roles_format_inclusive(gendered_roles_format: GenderedRolesFormatType):
        return gendered_roles_format in [
            GenderedRolesFormatType.BOTH,
            GenderedRolesFormatType.INCLUSIVE_GENDER,
        ]

    @staticmethod
    def gendered_roles_format_binary(gendered_roles_format: GenderedRolesFormatType):
        return gendered_roles_format in [
            GenderedRolesFormatType.BOTH,
            GenderedRolesFormatType.BINARY_GENDER,
        ]

    @staticmethod
    @lru_cache()
    def get_gender_separators(
        gender_separator: Union[
            GermanGenderEndingType | FrenchGenderSeparatorType | None
        ],
    ):
        if gender_separator is None:
            return "", False

        if gender_separator == GermanGenderEndingType.INKLUSIVUM:
            # The Inklusivum is a declension system, not a separator, so this
            # stands in for one. Nothing may write it into a word: see
            # gender_format.write_slash_forms.
            return INKLUSIVUM_SEPARATOR, False

        if gender_separator in GermanGenderEndingType._member_map_.values():
            # German formats are more than a character between two parts (the
            # Binnen-I, the brackets), so the format itself is passed on and
            # written by app/gender_format.py, as the format switch writes it.
            separator = GermanGenderEndingType(gender_separator)
            separate_gender_plural = False
        else:
            separator = gender_separator[0]
            separate_gender_plural = gender_separator.endswith("s")

        return separator, separate_gender_plural

    @field_validator("preferred_languages", mode="before")
    @classmethod
    def valid_preferred_languages(cls, v):
        if isinstance(v, str) and v != "":
            v = [s.strip() for s in v.split(",")]

        if isinstance(v, list) and v != []:
            for lang in v:
                if lang not in Config._supported_langs.default:
                    raise ValueError(
                        "Contains not supported preferred_languages: " + ",".join(v)
                    )

            return v

        return []

    @field_validator("preferred_variants", mode="before")
    @classmethod
    def valid_preferred_variants(cls, v):
        if isinstance(v, str) and v != "":
            v = [s.strip() for s in v.split(",")]

        if isinstance(v, list) and v != []:
            for lang in v:
                if lang not in Config._supported_locales.default:
                    raise ValueError(
                        "Contains not supported preferred_variants: " + ",".join(v)
                    )

            return v

        return []

    @field_validator("disabled_categories", mode="before")
    @classmethod
    def valid_disabled_categories(cls, v):
        if isinstance(v, str):
            return v.split(",")
        return v


class StatusType(str, Enum):
    FORCE = "force"
    SUGGESTION = "suggestion"


class BooleanConfigType(BaseModel):
    value: bool
    status: StatusType


class LangVariantConfigType(BaseModel):
    value: list[LangVariantType]
    status: StatusType


class GermanGenderEndingConfigType(BaseModel):
    value: GermanGenderEndingType
    status: StatusType


class FrenchGenderSeparatorConfigType(BaseModel):
    value: FrenchGenderSeparatorType
    status: StatusType


class FrenchGenderSuffixConfigType(BaseModel):
    value: FrenchGenderSuffixType
    status: StatusType


class GenderedRolesFormatConfigType(BaseModel):
    value: GenderedRolesFormatType
    status: StatusType


class RuleConfig(BaseModel):
    store_context: Optional[BooleanConfigType] = None
    llm_alternatives: Optional[BooleanConfigType] = None
    confirm_before_checking: Optional[BooleanConfigType] = None
    preferred_variants: Optional[LangVariantConfigType] = None
    german_gender_ending: Optional[GermanGenderEndingConfigType] = None
    french_gender_separator: Optional[FrenchGenderSeparatorConfigType] = None
    french_gender_suffix: Optional[FrenchGenderSuffixConfigType] = None
    gendered_roles_format: Optional[GenderedRolesFormatConfigType] = None
    categories: Optional[dict[str, BooleanConfigType]] = Field(default_factory=dict)
    force_categories: Optional[list[str]] = Field(default_factory=list)
    addons: Optional[list[str]] = None
    show_inspiration_alternatives: Optional[BooleanConfigType] = None

    @field_validator("preferred_variants", mode="before")
    @classmethod
    def valid_preferred_variants(cls, v):
        if v is None:
            return

        if "value" in v and isinstance(v["value"], str) and v["value"] != "":
            v["value"] = [s.strip() for s in v.split(",")]

        if isinstance(v["value"], list) and v["value"] != []:
            for lang in v["value"]:
                if lang not in Config._supported_locales.default:
                    raise ValueError(
                        "Contains not supported preferred_variants: " + ",".join(v)
                    )

            return v


class Image(BaseModel):
    src: str
    width: Optional[int] = None
    height: Optional[int] = None
    alt: Optional[str] = None


class Explanation(BaseModel):
    text: str
    long_text: Optional[str] = None
    video_url: Optional[str] = None
    image_url: Optional[Image] = None
    icon: Optional[str] = None
    icon_image: Optional[str] = None
    url: Optional[str] = None


class TermReplacement(BaseModel):
    alternatives: list[str]
    explanation: Optional[Explanation] = None
    proficiency_level: Optional[str] = None
    word_type: Optional[str] = None


class DomainType(str, Enum):
    DENY = "deny"
    ALLOW = "allow"


class DomainConfig(BaseModel):
    list: list[str]
    type: DomainType


class ConfRequest(BaseModel):
    id: str
    name: str
    config: RuleConfig
    false_positives: list[str] = Field(default_factory=list)
    term_replacements: dict[str, TermReplacement | dict] = Field(default_factory=dict)
    domains: Optional[DomainConfig] = None
    config_hash: Optional[str] = None
    sync_date: Optional[str] = None


class UserConfRequest(ConfRequest):
    email: str
    organization_id: Optional[str] = None
    # Every team the person belongs to. A managed key for a team only works
    # while its team is listed here (app/auth_service.py).
    teams: Optional[list[str]] = None
    notifications: Optional[int] = None
    has_consented_to_mailing: Optional[bool] = None
    team_analytics: Optional[bool] = None


class OrganizationConfRequest(ConfRequest):
    # The team's share of the LLM: requests per minute for all its members
    # and keys together (Prompt._count_request). None: no per-team limit.
    llm_requests_per_minute: Optional[int] = Field(None, ge=1)


class ConfResponse(BaseModel):
    id: str
    name: str
    config: RuleConfig
    false_positives: list[str] = Field(default_factory=list)
    term_replacements: dict[str, TermReplacement] = Field(default_factory=dict)
    domains: Optional[DomainConfig] = None
    config_hash: Optional[str] = None


class UserConfResponse(ConfRequest):
    email: str
    organization_id: Optional[str] = None
    teams: Optional[list[str]] = None
    organization_name: Optional[str] = None
    organization_config: Optional[RuleConfig] = None
    organization_false_positives: Optional[list[str]] = Field(default_factory=list)
    organization_term_replacements: Optional[dict[str, TermReplacement]] = Field(
        default_factory=dict
    )
    organization_domains: Optional[DomainConfig] = None
    organization_config_hash: Optional[str] = None
    notifications: Optional[int] = None
    has_consented_to_mailing: Optional[bool] = None
    team_analytics: Optional[bool] = None


class BaseRequestIn(BaseModel):
    client: Optional[str] = None
    config: Optional[Config] = Field(default_factory=Config)

    @field_validator("config", mode="before")
    @classmethod
    def null_config_is_no_config(cls, config):
        """`"config": null` means the same as no config, rather than a None
        the config layers would trip over."""
        return Config() if config is None else config

    config_hash: Optional[str] = None
    organization_config_hash: Optional[str] = None


# What one rephrasing may send the LLM: the sentence, and alternatives as
# long as it. A finding has ALTERNATIVES_MAX_COUNT alternatives (5 by
# default); the count leaves room for a config that asks for more.
REPHRASE_SENTENCE_MAX_LENGTH = 300
REPHRASE_ALTERNATIVES_MAX_COUNT = 50


class RephraseAlternative(BaseModel):
    text: Annotated[str, Len(max_length=REPHRASE_SENTENCE_MAX_LENGTH)]
    collective_noun: Optional[bool] = None
    gender_role: Optional[GenderedRolesFormatBasicType] = None
    male_form: Optional[
        Annotated[str, Len(max_length=REPHRASE_SENTENCE_MAX_LENGTH)]
    ] = None
    female_form: Optional[
        Annotated[str, Len(max_length=REPHRASE_SENTENCE_MAX_LENGTH)]
    ] = None


class RephraseRequestIn(BaseRequestIn):
    type: str = "rephrase"
    sentence: Annotated[str, Len(min_length=1, max_length=REPHRASE_SENTENCE_MAX_LENGTH)]
    # The words of `sentence` the alternatives replace, from `start`.
    text: Annotated[str, Len(min_length=1, max_length=REPHRASE_SENTENCE_MAX_LENGTH)]
    start: int
    alternatives: Annotated[
        list[RephraseAlternative], Len(max_length=REPHRASE_ALTERNATIVES_MAX_COUNT)
    ]
    gender_separator: Union[
        GermanGenderEndingType | FrenchGenderSeparatorType | None
    ] = None
    lang: LangType

    def gender_format(
        self,
    ) -> GermanGenderEndingType | FrenchGenderSeparatorType | None:
        """The gender format to write the rephrasing in: `gender_separator`
        where it is one of `lang`'s formats, otherwise that language's default,
        so a German request without one, or with a French one, still gets a
        German form."""
        defaults = {
            LangType.DE: (GermanGenderEndingType, "german_gender_ending"),
            LangType.FR: (FrenchGenderSeparatorType, "french_gender_separator"),
        }
        if self.lang not in defaults:
            return None
        kind, field = defaults[self.lang]
        if isinstance(self.gender_separator, kind):
            return self.gender_separator

        return Config.model_fields[field].default

    @model_validator(mode="after")
    def text_is_in_sentence(self):
        """`text` names words of `sentence`, and `start` a place in it.

        Clients count `start` in UTF-16 code units, which differ from
        Python's characters after an emoji, so it is bounded in those."""
        if self.text not in self.sentence:
            raise ValueError("text must be part of sentence")
        if not 0 <= self.start <= utf16_units(self.sentence):
            raise ValueError("start must be within sentence")

        return self


WRITE_PROMPT_MAX_LENGTH = 1000
WRITE_TEXT_MAX_LENGTH = 4000


class WriteRequestIn(BaseRequestIn):
    type: str = "write"
    # What to do: "make it shorter", "write a job ad for a nurse", ...
    prompt: Annotated[str, Len(min_length=1, max_length=WRITE_PROMPT_MAX_LENGTH)]
    # The text to change. Empty means write a new one from the prompt alone.
    text: Annotated[str, Len(max_length=WRITE_TEXT_MAX_LENGTH)] = ""
    lang: Optional[LangWithAutoType] = LangWithAutoType.AUTO


class GuardrailInputIn(BaseRequestIn):
    type: str = "guardrail_input"
    # Chat messages as the gateway has them. Plain dicts, so that whatever else
    # a message carries (tool calls, names, a null content) comes back as it was.
    messages: Annotated[list[dict[str, Any]], Len(min_length=1)]
    lang: Optional[LangWithAutoType] = LangWithAutoType.AUTO


class GuardrailInputOut(BaseModel):
    # "none": the system message carries the guidance already, and the
    # messages come back unchanged.
    action: Literal["modify", "none"] = "modify"
    messages: list[dict[str, Any]]
    guidance: str


class CheckRequestIn(BaseRequestIn):
    type: str = "check"
    text: str
    lang: Optional[LangWithAutoType] = LangWithAutoType.AUTO
    id: Optional[str] = None


# The longest text /v2.4/check accepts; more is refused with a 422. Only
# TEXT_MAX_LENGTH characters of it are checked, the rest is cut off and
# `limit_reached` says so, so this only keeps a client from sending far more
# than will ever be read. A hundred times the default TEXT_MAX_LENGTH: the
# extension sends at most 1000 characters, the Word plugin a paragraph.
CHECK_TEXT_MAX_LENGTH = 100000


class CheckBodyIn(CheckRequestIn):
    """A check request as a client sends it. CheckRequestIn itself is also
    built for texts the server has, such as a guardrail answer, which have
    their own limits."""

    text: Annotated[str, Len(max_length=CHECK_TEXT_MAX_LENGTH)]


class ResultEdit(BaseModel):
    """The change to the checked text for an alternative: replace `start`
    to `end` (UTF-16 code units, like a result's) by `text`."""

    start: int
    end: int
    text: str


class ResultAlternative(BaseModel):
    text: Optional[str] = None
    remove: Optional[bool] = None
    inspiration: Optional[bool] = None
    collective_noun: Optional[bool] = None
    type: Optional[AlternativeType] = None
    url: Optional[str] = None
    context: Optional[str] = None
    male_form: Optional[str] = None
    female_form: Optional[str] = None
    gender_role: Optional[GenderedRolesFormatBasicType] = None
    # Whether this alternative fits the sentence (app/sentence_fit.py):
    # "fits" as it is, after applying `edit` ("edit"), or only after a
    # "rewrite" through /v1.0/rephrase, because a word outside the finding
    # would no longer agree with it. Absent when it was not checked.
    sentence_fit: Optional[Literal["fits", "edit", "rewrite"]] = None
    edit: Optional[ResultEdit] = None


class ResultExplanation(Explanation):
    context: Optional[str] = None
    content: Optional[ContentType] = None


class ResultOut(BaseModel):
    text: str
    text_id: str
    context: Optional[str] = None
    category: Optional[str] = None
    subcategory: Optional[str] = None
    start: int
    end: int
    alternatives: list[ResultAlternative] | None = None
    label: Optional[str] = None
    explanation: Optional[ResultExplanation] = None
    gravity: Optional[float] = None
    proficiency_level: Optional[str] = None
    source: Optional[ResultSource] = None
    # Set on alerts safe to accept all at once: accepting
    # `alternatives[bulk_alternative]` of every one, in any order, gives the
    # same text, and they never overlap. "gender_format" marks the switch to
    # the configured gender format, generic masculines included.
    bulk: Optional[str] = None
    bulk_alternative: Optional[int] = None

    @staticmethod
    def factory(
        config: Config,
        client: namedtuple,
        language: Language,
        text: str,
        text_id: str,
        full_text: str,
        offsets: dict,
        subcategory: str,
        start: int,
        end: int | None = None,
        alternatives: list[Alternative] | None = None,
        label: str | None = None,
        explanation: str | None = None,
        url: str | None = None,
        icon: str | None = None,
        explanation_context: str | None = None,
        source: Optional[ResultSource] = None,
        content: str | None = None,
        gravity: float | None = None,
        proficiency_level: str | None = None,
        icon_image: str | None = None,
        long_explanation: str | None = None,
        video_url: str | None = None,
        image_url: str | None = None,
        verdicts: list | None = None,
    ):
        """``verdicts`` (app/sentence_fit.py) runs parallel to
        ``alternatives``; it is kept apart from them because a rule's
        alternatives are shared between requests."""
        if end is None:
            end = start + len(text)

        context = None
        if config.store_context:
            context_start = max(int(start) - 100, 0)
            context_end = min(int(end) + 100, len(full_text))
            context = full_text[context_start:context_end]

            privacy_filter = get_privacy_filter()
            context = privacy_filter.clean_var(context)

        subcategory_name = get_category_name(subcategory)
        subcategory_data = get_category(subcategory_name)

        if subcategory_data is not None and "category" in subcategory_data:
            category = subcategory_data["category"]
            subcategory_key = subcategory_name
            category_data = subcategory_data
        else:
            subcategory_key = subcategory
            category = subcategory
            category_data = get_category(category)

        if category_data is not None:
            if icon_image is None and "emoji_image" in category_data:
                # If the corporate_rules rule has an emoji set, use that in place of the emoji_image
                icon_image = (
                    category_data["emoji_image"]
                    if subcategory != "corporate_rules" or icon is None
                    else None
                )

            if icon is None and "emoji" in category_data:
                icon = category_data["emoji"]

            if proficiency_level is None and "proficiency_level" in category_data:
                proficiency_level = get_proficiency_level(subcategory_key)

            if category != "orthography":
                label = language._(subcategory_key, "hs_name")
                category_label = language._(category, "hs_name")
                if category_label != "" and category_label != label:
                    label = (
                        category_label if label == "" else category_label + ": " + label
                    )

                if language._(subcategory_key, "lead_video"):
                    content = ContentType("video")
                elif language._(subcategory_key, "hard_facts"):
                    content = ContentType("advanced")

        if (
            icon_image is None
            and category == "gender-orientation"
            and language.lang == LangType.DE
            and config.german_gender_ending == GermanGenderEndingType.INKLUSIVUM
            and any(
                alternative.is_in_gender_format() for alternative in alternatives or []
            )
        ):
            # The ending's own logo replaces the emoji on a finding whose
            # suggestions are in the user's chosen system, whichever rule
            # produced them ("De Lehrere", "En"); a neutral rewording
            # ("Mannstunden" -> "Arbeitsstunden") keeps the emoji. Data comes
            # from the dashboard via config_options.json; clients without
            # icon_image support keep the emoji icon.
            icon_image = (
                get_config_option_labels()
                .get("german_gender_ending", {})
                .get("icon_image", {})
                .get(config.german_gender_ending)
            )

        if category != "orthography" and category != "corporate_rules" and url is None:
            url = language._(subcategory, "canonical_url")
            if url is not None and len(url) == 0:
                url = None

            if (
                url is not None
                and client.name == "web-ext"
                and client.version < VersionString("1.34.0")
            ):
                url += "?reducedView=true"

        explanation = (
            explanation
            if explanation
            else language._(subcategory_key, "short_explanation")
        )

        if category != "orthography":
            long_explanation = (
                long_explanation
                if long_explanation
                else language._(subcategory_key, "sub_head")
            )
            if long_explanation is None or long_explanation == "":
                # The short explanation is plain text (and an organisation's
                # own words for its term replacements), long_text is HTML to
                # clients, so it is escaped to show as written.
                long_explanation = (
                    html.escape(explanation, quote=False)
                    if explanation
                    else explanation
                )

            video_url = (
                video_url
                if video_url
                else language._(subcategory_key, "lead_video_url")
            )
            if video_url == "":
                video_url = None

            image_url = (
                image_url if image_url else language._(subcategory_key, "lead_image")
            )
            if not isinstance(image_url, dict):
                image_url = None

        if language.lang == LangType.FR and alternatives:
            # Imported here: gender_format builds on these models.
            from app.gender_format import french_suffix_form

            # Before cleaning, which drops an alternative that is the text
            # itself or another one; on copies, as a rule's alternatives are
            # shared between requests.
            separator = config.french_gender_separator.value[0]
            converted = []
            for alternative in alternatives:
                if isinstance(alternative.lemma, str):
                    lemma = french_suffix_form(
                        alternative.lemma, config.french_gender_suffix, separator
                    )
                    if lemma != alternative.lemma:
                        alternative = copy.copy(alternative)
                        alternative.lemma = lemma
                converted.append(alternative)
            alternatives = converted

        (
            text,
            start,
            alternatives,
            written_as_alternative,
        ) = ResultOut.clean_alternatives(
            language,
            text,
            category,
            start,
            ResultOut.isUpper(text, text_id, full_text, start, category, language.lang),
            alternatives,
            config.alternatives_max_count,
            verdicts,
            full_text=full_text,
            end=end,
            offsets=offsets,
        )

        if category == "orthography":
            label = language.convert_sharp_ss(label)
            explanation = language.convert_sharp_ss(explanation)

        gravity = map_gravity(subcategory) if gravity is None else gravity
        if (
            written_as_alternative
            and not alternatives
            and category == "gender-orientation"
        ):
            # The text is already the inclusive form the rule suggests (`un·e
            # propriétaire`): a confirmation, not an issue to fix. Elsewhere,
            # as an orthography finding that de-CH's ss turns into its own
            # text, it stays a finding.
            gravity = None

        if language.locale == "en-GB":
            label = Language.convert_to(label, language.locale)
            explanation = Language.convert_to(explanation, language.locale)
            explanation_context = Language.convert_to(
                explanation_context, language.locale
            )

        explanation = {
            "text": explanation,
            "icon": icon,
            "icon_image": icon_image,
            "url": url,
            "context": explanation_context,
            "content": content,
            "long_text": long_explanation,
            "video_url": video_url,
            "image_url": image_url,
        }

        if offsets and len(offsets["chars"]) > end:
            utf16_start = offsets["chars"][start]
            utf16_end = offsets["chars"][end]
        else:
            utf16_start = start
            utf16_end = end

        return ResultOut(
            text=text,
            text_id=text_id,
            context=context,
            category=category,
            subcategory=subcategory,
            start=utf16_start,
            end=utf16_end,
            alternatives=alternatives,
            label=label,
            explanation=explanation,
            gravity=gravity,
            proficiency_level=proficiency_level,
            source=source,
        )

    @staticmethod
    def upper_first(text):
        if not text:
            return text

        return text[0].upper() + text[1:]

    @staticmethod
    def clean_alternatives(
        language: Language,
        text: str,
        category: str,
        start: int,
        is_upper: bool,
        alternatives: list[Alternative],
        alternatives_max_count: int,
        verdicts: list | None = None,
        full_text: str | None = None,
        end: int | None = None,
        offsets: dict | None = None,
    ):
        # Imported here: sentence_fit builds on these models.
        from app.sentence_fit import Fit, compose_edit

        def utf16(position: int) -> int:
            if offsets and len(offsets["chars"]) > position:
                return offsets["chars"][position]
            return position

        if alternatives is None:
            return text, start, [], False

        written_as_alternative = False
        cleaned_alternatives = {}

        for index, alternative in enumerate(alternatives):
            verdict = verdicts[index] if verdicts else None
            if alternative.is_remove:
                variation = ResultAlternative(
                    remove=True,
                    context=alternative.label,
                )

                cleaned_alternatives[alternative.lemma] = variation
            else:
                if alternative != " ":
                    alternative.lemma = alternative.lemma.strip()

                if category != "orthography":
                    if is_upper:
                        alternative.lemma = ResultOut.upper_first(alternative.lemma)
                        alternative.male_form = ResultOut.upper_first(
                            alternative.male_form
                        )
                        alternative.female_form = ResultOut.upper_first(
                            alternative.female_form
                        )
                elif alternative.lemma is not None:
                    alternative.lemma = language.convert_sharp_ss(alternative.lemma)

                if alternative.lemma == text:
                    written_as_alternative = True
                    continue

                if alternative.is_inspiration:
                    if (
                        alternative.label is not None
                        and len(alternative.label)
                        and "💡" not in alternative.label
                    ):
                        alternative.label = "💡 " + alternative.label
                    else:
                        alternative.label = "💡"

                variation = ResultAlternative(
                    text=alternative.lemma,
                    inspiration=(True if alternative.is_inspiration else None),
                    context=alternative.label,
                    collective_noun=(
                        True
                        if alternative.is_collective_noun
                        and language.lang == LangType.FR
                        else None
                    ),
                    male_form=alternative.male_form,
                    female_form=alternative.female_form,
                    gender_role=alternative.gender_role,
                    sentence_fit=None if verdict is None else str(verdict.fit),
                )
                if verdict is not None and verdict.fit == Fit.EDIT:
                    # After the casing above, so the edit holds the text shown.
                    edit_start, edit_end, edit_text = compose_edit(
                        full_text,
                        start,
                        start + len(text) if end is None else end,
                        variation.text,
                        verdict.replacements,
                    )
                    variation.edit = ResultEdit(
                        start=utf16(edit_start), end=utf16(edit_end), text=edit_text
                    )

                if alternative.type != AlternativeType.DEFAULT:
                    variation.type = alternative.type
                    variation.url = alternative.url

                # A duplicate replaces the earlier one, but the more cautious
                # of their verdicts holds, with its edit.
                earlier = cleaned_alternatives.get(alternative.lemma)
                # A suggestion is not replaced by the same text as an
                # inspiration, which would take over its verdict.
                if (
                    earlier is not None
                    and variation.inspiration
                    and not earlier.inspiration
                ):
                    continue
                caution = {Fit.FITS: 0, Fit.EDIT: 1, Fit.REWRITE: 2}
                if (
                    earlier is not None
                    and earlier.sentence_fit is not None
                    and caution[earlier.sentence_fit]
                    > caution.get(variation.sentence_fit, -1)
                ):
                    variation.sentence_fit = earlier.sentence_fit
                    variation.edit = earlier.edit

                cleaned_alternatives[alternative.lemma] = variation

            if (
                alternatives_max_count is not None
                and len(cleaned_alternatives) >= alternatives_max_count
            ):
                break

        cleaned_alternatives = list(cleaned_alternatives.values())
        if (
            alternatives_max_count is not None
            and len(cleaned_alternatives) >= alternatives_max_count
        ):
            cleaned_alternatives = cleaned_alternatives[0:alternatives_max_count]

        return text, start, cleaned_alternatives, written_as_alternative

    @staticmethod
    def isUpper(
        text: str, text_id: str, full_text: str, start: int, category: str, lang: str
    ):
        if category != "orthography" and text[0].isupper():
            if text_id[0].islower():
                return True

            punctuation = "[.!?:]" if lang == LangType.DE else "[.!?]"

            preceding_text = full_text[max(0, start - 5) : start]
            if (
                re.search(r"^ {0,5}$", preceding_text) is not None
                or re.search(r"\s{3,5}$", preceding_text, re.MULTILINE) is not None
                or re.search(punctuation + r"\s{0,5}$", preceding_text, re.MULTILINE)
                is not None
            ):
                return True

        return False


class ErrorMessage(BaseModel):
    message: str


class Result(BaseModel):
    detail: list

    @staticmethod
    def factory(detail: str):
        detail = [
            {
                "loc": [
                    "body",
                    "text",
                ],
                "msg": detail,
                "type": "value_error.not_supported",
            }
        ]

        return Result(detail)

    def __init__(self, detail: str):
        object.__setattr__(self, "detail", detail)


class ResultConf(BaseModel):
    id: str
    name: str
    config: Optional[RuleConfig] = None
    organization_id: Optional[str] = None
    organization_name: Optional[str] = None
    organization_config: Optional[RuleConfig] = None
    domains: Optional[DomainConfig] = None
    organization_domains: Optional[DomainConfig] = None
    config_hash: Optional[str] = None
    organization_config_hash: Optional[str] = None


class CategoryGroupOut(BaseModel):
    key: str
    label: Optional[str] = None


class CategoryOut(CategoryGroupOut):
    parent: str
    # The key of the stricter variant, where there is one. Independent of
    # `key`: switching the category off entirely means disabling both.
    advanced_key: Optional[str] = None
    proficiency_level: Optional[str] = None


class CategoriesOut(BaseModel):
    categories: list[CategoryOut]
    groups: list[CategoryGroupOut]


class FeatureOut(BaseModel):
    """One feature of this deployment. `available` whether it is there at all;
    `allowed` whether the requesting key may use it, only where a key was sent
    and only for features some keys are refused; `values` what it offers,
    where that is a list (the loaded languages)."""

    available: bool
    allowed: Optional[bool] = None
    values: Optional[list[str]] = None
    # How clients should use it, where the deployment decides.
    mode: Optional[str] = None


class FeaturesOut(BaseModel):
    features: dict[str, FeatureOut]


class ConfigOptionOut(BaseModel):
    values: list[str]
    default: Optional[str] = None
    # Value -> display label. Absent for values the dashboard has no wording
    # for; clients fall back to showing the value itself.
    labels: dict[str, str] = {}


class ConfigOptionsOut(BaseModel):
    options: dict[str, ConfigOptionOut]


class RephrasesOut(BaseModel):
    sentence: str
    results: dict[str, str]
    # The model that wrote the rephrasings: the one that answered if the
    # provider said, else the configured LLM_MODEL.
    model: Optional[str] = None

    @staticmethod
    def factory(sentence: str, results: dict[str, str], model: str | None = None):
        return RephrasesOut(sentence=sentence, results=results, model=model)


class EditOut(BaseModel):
    op: Literal["equal", "insert", "delete"]
    text: str


class PromptOut(BaseModel):
    check_results: list[ResultOut]
    initial_response: Optional[str] = None
    limit_reached: bool
    reviewed_response: Optional[str] = None
    # Word diff from initial_response to reviewed_response; /v1.0/write only.
    edits: Optional[list[EditOut]] = None
    # /v1.0/write only: the model of the last call that answered (the
    # review's, if there was one), else the configured LLM_MODEL.
    model: Optional[str] = None


class ResultsOut(BaseModel):
    results: list[ResultOut]
    language: str
    limit_reached: bool = False
    config_changed: Optional[bool] = None
    notifications: Optional[int] = None
    has_consented_to_mailing: Optional[bool] = None
    gender_separator: Union[
        GermanGenderEndingType | FrenchGenderSeparatorType | None
    ] = None
    # The `bulk` groups results of this request can carry, whether or not any
    # does: ["gender_format"] where switching the gender format is supported
    # for this language and config. Always sent, unlike an absent `bulk`, so a
    # client can tell an API without bulk actions from a text without any.
    bulk_actions: list[str] = Field(default_factory=list)


class GuardrailGuidanceOut(BaseModel):
    guidance: str


class GuardrailOutputIn(BaseRequestIn):
    type: str = "guardrail_output"
    # The model's answer, the part of it a person will read.
    response: str
    lang: Optional[LangWithAutoType] = LangWithAutoType.AUTO
    # When the answer fails: read as the request setting the config's
    # `guardrail_threshold`, so a key that forces one overrules it.
    threshold: Optional[GuardrailThreshold] = None


class GuardrailOutputOut(BaseModel):
    verdict: Literal["pass", "fail"]
    findings: list[ResultOut]
    language: Optional[str] = None
    limit_reached: bool
    # The message to send the model on a fail: it quotes the answer, so it
    # works with or without the conversation before it.
    reask: Optional[dict[str, str]] = None
    # On a fail, the levels whose limit was reached.
    failed_on: Optional[list[str]] = None

    # Always in the answer, `null` where the language could not be told.
    model_config = {
        "json_schema_extra": {
            "required": ["verdict", "findings", "language", "limit_reached"]
        }
    }


class LitellmGuardrailParams(BaseModel):
    """`additional_provider_specific_params` in a LiteLLM guardrail config."""

    lang: LangWithAutoType = LangWithAutoType.AUTO
    # These three are read as the request setting the config's
    # `guardrail_threshold`, `guardrail_on_fail` and `guardrail_explain`, so a
    # key that forces one overrules them. Unset, the key's config applies.
    threshold: Optional[GuardrailThreshold] = None
    # What a failing answer becomes: the answer with Witty's findings appended,
    # or LiteLLM's refusal.
    on_fail: Optional[Literal["annotate", "block"]] = None
    # Whether the note or the block reason says why, not only what: Witty's
    # influence on the answer is the point of showing it at all.
    explain: Optional[bool] = None


class LitellmGuardrailIn(BaseRequestIn):
    """What LiteLLM's Generic Guardrail API (beta) sends; fields Witty does not
    use are ignored."""

    type: str = "guardrail_litellm"
    texts: list[str] = Field(default_factory=list)
    input_type: Literal["request", "response"]
    structured_messages: Optional[list[dict[str, Any]]] = None
    additional_provider_specific_params: LitellmGuardrailParams = Field(
        default_factory=LitellmGuardrailParams
    )


class LitellmGuardrailOut(BaseModel):
    action: Literal["NONE", "BLOCKED", "GUARDRAIL_INTERVENED"]
    blocked_reason: Optional[str] = None
    texts: Optional[list[str]] = None
    structured_messages: Optional[list[dict[str, Any]]] = None


class PrettyJSONResponse(Response):
    media_type = "application/json"

    def render(self, content: Any) -> bytes:
        return json.dumps(
            content,
            ensure_ascii=False,
            allow_nan=False,
            indent=4,
            separators=(", ", ": "),
        ).encode("utf-8")
