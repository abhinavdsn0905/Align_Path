"""Evaluate deterministic extraction (and optional shadow LLM) on annotated datasets."""

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from webapp.ai.extraction.evaluation import evaluate_annotated_pairs, evaluate_csv_dataset
from webapp.ai.providers import ProviderConfigurationError, create_provider


class Command(BaseCommand):
    help = "Run offline evaluation on annotated CV/JD benchmarks or Capstone validation CSVs."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dataset",
            choices=["benchmark", "resume-csv", "jd-csv"],
            default="benchmark",
            help="Dataset to evaluate.",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Optional row limit for CSV evaluation.",
        )
        parser.add_argument(
            "--shadow-llm",
            action="store_true",
            help="Also run the configured LLM provider on benchmark pairs.",
        )

    def handle(self, *args, **options):
        dataset = options["dataset"]
        if dataset == "benchmark":
            fixture_path = Path(settings.BASE_DIR) / "webapp" / "ai" / "extraction" / "benchmark_fixtures.json"
            pairs = json.loads(fixture_path.read_text(encoding="utf-8"))
            provider = None
            if options["shadow_llm"]:
                try:
                    provider = create_provider(purpose="extraction")
                except ProviderConfigurationError as exc:
                    raise CommandError(f"Cannot initialize shadow provider: {exc.code}") from None
            report = evaluate_annotated_pairs(pairs, provider=provider)
        elif dataset == "resume-csv":
            csv_path = Path(settings.BASE_DIR).parent / "Datasets" / "resume_skill_validation_annotated.csv"
            if not csv_path.is_file():
                raise CommandError(f"Dataset not found: {csv_path}")
            report = evaluate_csv_dataset(
                csv_path,
                document_type="resume",
                text_column="Resume_str",
                gold_column="manual_skills",
                limit=options["limit"],
            )
        else:
            csv_path = Path(settings.BASE_DIR).parent / "Datasets" / "skill_extraction_validation.csv"
            if not csv_path.is_file():
                raise CommandError(f"Dataset not found: {csv_path}")
            report = evaluate_csv_dataset(
                csv_path,
                document_type="job",
                text_column="jobdescription",
                gold_column="manual_skills",
                limit=options["limit"],
            )

        self.stdout.write(json.dumps(report, indent=2))
