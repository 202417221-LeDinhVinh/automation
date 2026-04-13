import ast
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List

from bson.regex import Regex
from pymongo import MongoClient

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional dependency
    load_dotenv = None


@dataclass(frozen=True)
class AppConfig:
    mongo_uri: str


def load_environment() -> AppConfig:
    """Load required settings from the environment or an optional .env file."""
    if load_dotenv is not None:
        load_dotenv()

    mongo_uri = os.getenv("MONGODB_URI", "").strip()
    if not mongo_uri:
        raise ValueError("Missing required environment variable: MONGODB_URI")

    return AppConfig(mongo_uri=mongo_uri)


def parse_gemini_regex_output(raw_text: str) -> dict:
    """
    Strip markdown fences from model output and convert /pattern/i literals into
    compiled Python regex objects for MongoDB queries.
    """
    cleaned = raw_text.strip()

    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    regex_patterns = []

    def replace_regex_literals(text: str) -> str:
        result = []
        i = 0

        while i < len(text):
            char = text[i]
            if char != "/":
                result.append(char)
                i += 1
                continue

            j = i + 1
            escaped = False
            pattern_chars = []

            while j < len(text):
                current = text[j]
                if escaped:
                    pattern_chars.append(current)
                    escaped = False
                elif current == "\\":
                    pattern_chars.append(current)
                    escaped = True
                elif current == "/":
                    break
                else:
                    pattern_chars.append(current)
                j += 1

            if j >= len(text) or text[j] != "/":
                raise ValueError("Unterminated regex literal in model output.")

            j += 1
            flags_chars = []
            while j < len(text) and text[j].isalpha():
                flags_chars.append(text[j])
                j += 1

            flags = "".join(flags_chars)
            re_flags = 0
            if "i" in flags:
                re_flags |= re.IGNORECASE
            if "m" in flags:
                re_flags |= re.MULTILINE
            if "s" in flags:
                re_flags |= re.DOTALL

            compiled = re.compile("".join(pattern_chars), re_flags)
            placeholder = f"__REGEX_{len(regex_patterns)}__"
            regex_patterns.append((placeholder, compiled))
            result.append(f'"{placeholder}"')
            i = j

        return "".join(result)

    cleaned = replace_regex_literals(cleaned)

    cleaned = re.sub(r"([{\[,]\s*)([A-Za-z_$][A-Za-z0-9_$]*)\s*:", r'\1"\2":', cleaned)
    cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)

    try:
        parsed = ast.literal_eval(cleaned)
    except (SyntaxError, ValueError) as exc:
        raise ValueError(f"Failed to parse model output: {raw_text}") from exc

    placeholder_map = dict(regex_patterns)

    def restore_regexes(value):
        if isinstance(value, str) and value in placeholder_map:
            return placeholder_map[value]
        if isinstance(value, list):
            return [restore_regexes(item) for item in value]
        if isinstance(value, dict):
            return {key: restore_regexes(item) for key, item in value.items()}
        return value

    restored = restore_regexes(parsed)
    if not isinstance(restored, dict):
        raise ValueError("Model output did not parse into a dictionary.")

    return restored


def query_matching_ids(mongo_uri: str, query: dict) -> List[str]:
    """Query MongoDB and return matching document _id values as strings."""

    def to_bson_regex(value):
        if isinstance(value, re.Pattern):
            options = ""
            if value.flags & re.IGNORECASE:
                options += "i"
            if value.flags & re.MULTILINE:
                options += "m"
            if value.flags & re.DOTALL:
                options += "s"
            return Regex(value.pattern, options)
        if isinstance(value, list):
            return [to_bson_regex(item) for item in value]
        if isinstance(value, dict):
            return {key: to_bson_regex(item) for key, item in value.items()}
        return value

    mongo_query = to_bson_regex(query)

    with MongoClient(mongo_uri) as client:
        collection = client["test"]["questions"]
        documents = collection.find(mongo_query, {"_id": 1})
        return [str(document["_id"]) for document in documents]


def main() -> None:
    config = load_environment()

    if len(sys.argv) != 2:
        raise SystemExit('Usage: python automation_agent.py "{ passage: /.../i, choices: { $all: [...] } }"')

    raw_query = sys.argv[1]
    parsed_query = parse_gemini_regex_output(raw_query)
    ids = query_matching_ids(config.mongo_uri, parsed_query)

    if ids:
        print(f"MATCHED_IDS:{','.join(ids)}")
    else:
        print("MATCHED_IDS:NONE")


if __name__ == "__main__":
    main()
