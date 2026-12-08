from django.test import SimpleTestCase

from skills.extraction import extract_job_skills, extract_resume_skills
from skills.vocabulary import load_vocabulary


class SkillExtractionTests(SimpleTestCase):
    def test_javascript_is_not_matched_as_java(self):
        result = extract_resume_skills("JavaScript frameworks and Java services.")

        self.assertEqual(
            [skill.skill_id for skill in result.canonical_skills],
            ["java", "javascript"],
        )
        javascript = next(item for item in result.mentions if item.surface_text == "JavaScript")
        self.assertEqual(javascript.skill_id, "javascript")

    def test_django_and_fastapi_are_separate_canonical_skills(self):
        result = extract_resume_skills("Skills\nDjango, FastAPI\n")

        self.assertEqual(
            {skill.skill_id: skill.canonical_name for skill in result.canonical_skills},
            {"django": "Django", "fastapi": "FastAPI"},
        )

    def test_data_structures_spelling_aliases_share_the_existing_canonical_id(self):
        result = extract_job_skills(
            "Required Skills\nData Structure & Algorithms\n"
            "core data structures/algorithms\n"
        )

        mentions = [item for item in result.mentions if item.status == "recognized"]
        self.assertEqual(len(mentions), 2)
        self.assertEqual({item.skill_id for item in mentions}, {"data-structures-algorithms"})
        self.assertEqual(
            {item.canonical_name for item in mentions},
            {"Data Structures & Algorithms"},
        )

    def test_llm_apis_and_api_integration_remain_review_candidates(self):
        result = extract_job_skills(
            "Experience with LLM APIs and API integration."
        )

        candidates = {item.surface_text for item in result.unknown_candidates}
        self.assertIn("LLM APIs", candidates)
        self.assertIn("API integration", candidates)
        self.assertNotIn("llm-apis", {item.skill_id for item in result.canonical_skills})
        self.assertNotIn("api-integration", {item.skill_id for item in result.canonical_skills})

    def test_required_qualification_headings_classify_canonical_skills_as_required(self):
        result = extract_job_skills(
            "Required Qualifications & Skills\n"
            "Python\nSQL\nGit\nLinux\nData Structures & Algorithms\n"
        )
        recognized = {
            item.canonical_name: item
            for item in result.mentions
            if item.status == "recognized"
        }

        for name in ("Python", "SQL", "Git", "Linux", "Data Structures & Algorithms"):
            self.assertIn(name, recognized)
            self.assertEqual(recognized[name].requirement_class, "Required")

    def test_good_to_have_heading_classifies_preferred_skills(self):
        result = extract_job_skills(
            "Preferred / Good-to-Have Skills\nDocker\nCloud Platforms\n"
        )
        self.assertEqual(
            {mention.canonical_name: mention.requirement_class for mention in result.mentions},
            {"Docker": "Preferred", "Cloud Computing": "Preferred"},
        )

    def test_hiring_advice_is_not_promoted_to_formal_requirements(self):
        result = extract_job_skills(
            "What Hiring Managers Actually Look For in Freshers\n"
            "Python and Git can help demonstrate strong fundamentals.\n"
        )
        self.assertEqual(
            {mention.requirement_class for mention in result.mentions},
            {"Contextual/Uncertain"},
        )

    def test_electronics_and_communication_is_not_communication_skills(self):
        result = extract_resume_skills(
            "Education\nBachelor of Engineering in Electronics & Communication.\n"
        )
        self.assertNotIn("communication", {skill.skill_id for skill in result.canonical_skills})

    def test_explicit_communication_skills_phrase_remains_recognizable(self):
        result = extract_resume_skills("Skills\nCommunication Skills\n")
        self.assertEqual(result.canonical_skills[0].skill_id, "communication")

    def test_ml_stack_and_math_vocabulary_is_recognized_without_broad_matches(self):
        text = (
            "Skills\nMachine Learning (ML), Deep Learning, scikit-learn, PyTorch, "
            "TensorFlow, Statistics, Probability, Linear Algebra, "
            "Data Structures & Algorithms.\n"
        )
        result = extract_job_skills(text)
        found = {item.skill_id for item in result.canonical_skills}
        self.assertTrue({
            "machine-learning", "deep-learning", "scikit-learn", "pytorch",
            "tensorflow", "statistics", "probability", "linear-algebra",
            "data-structures-algorithms",
        }.issubset(found))
        self.assertFalse(any(item.status == "candidate" for item in result.mentions))

    def test_ml_abbreviation_without_machine_learning_context_remains_review_candidate(self):
        result = extract_job_skills("The ML team collaborates with clients.")
        ml = next(item for item in result.mentions if item.surface_text == "ML")
        self.assertEqual(ml.status, "candidate")
        self.assertEqual(ml.review_reason, "ambiguous_alias")

    def test_ml_concepts_phrase_uses_existing_context_sensitive_canonical_skill(self):
        result = extract_job_skills("Strong grasp of core ML concepts.")
        ml = next(item for item in result.mentions if item.surface_text == "ML")

        self.assertEqual(ml.status, "recognized")
        self.assertEqual(ml.skill_id, "machine-learning")

    def test_longest_overlapping_phrase_wins(self):
        vocabulary = load_vocabulary(
            [
                {
                    "id": "data-science",
                    "canonical_name": "Data Science",
                    "aliases": [],
                },
                {
                    "id": "science-professional",
                    "canonical_name": "Science Professional",
                    "aliases": [],
                },
            ]
        )

        result = extract_resume_skills("Data Science Professional experience.", vocabulary)

        self.assertEqual(len(result.mentions), 1)
        self.assertEqual(result.mentions[0].skill_id, "science-professional")
        self.assertEqual(result.mentions[0].surface_text, "Science Professional")

    def test_cplusplus_wins_over_the_short_c_alias(self):
        result = extract_resume_skills("C++ applications")

        self.assertEqual(len(result.mentions), 1)
        self.assertEqual(result.mentions[0].skill_id, "cpp")

    def test_duplicate_mentions_are_preserved_but_canonical_view_is_unique(self):
        result = extract_resume_skills("Python and Py; Python 3.")

        python_mentions = [item for item in result.mentions if item.skill_id == "python"]

        self.assertEqual(len(python_mentions), 3)
        self.assertEqual(len(result.canonical_skills), 1)
        self.assertEqual(len(result.canonical_skills[0].mentions), 3)

    def test_ambiguous_go_without_context_is_preserved_for_review(self):
        result = extract_resume_skills("I am ready to go.")

        candidate = next(item for item in result.unknown_candidates if item.surface_text == "go")
        self.assertEqual(candidate.status, "candidate")
        self.assertEqual(candidate.review_reason, "ambiguous_alias")
        self.assertIsNone(candidate.skill_id)

    def test_ambiguous_terms_in_skills_section_are_recognized(self):
        result = extract_resume_skills("Skills\nR\nGo\nC")

        self.assertEqual(
            {skill.skill_id for skill in result.canonical_skills},
            {"r-language", "go-language", "c-language"},
        )

    def test_ambiguous_go_is_recognized_with_programming_context(self):
        result = extract_resume_skills("Worked with Go software tools.")

        self.assertEqual(result.canonical_skills[0].skill_id, "go-language")

    def test_curated_terms_cover_multiple_domains_without_role_profiles(self):
        result = extract_resume_skills("Excel, SEO, and UX Design experience.")

        self.assertEqual(
            {item.skill_id for item in result.canonical_skills},
            {"excel", "seo", "ux-design"},
        )

    def test_word_boundary_avoids_short_alias_false_positives(self):
        result = extract_resume_skills("Research projects use careful reasoning.")

        self.assertEqual(result.mentions, ())

    def test_unknown_resume_phrases_are_candidates_not_confirmed_skills(self):
        result = extract_resume_skills(
            "Professional Experience\nExperience with Rust and FastAPI."
        )

        self.assertEqual(
            {item.surface_text for item in result.unknown_candidates},
            {"Rust"},
        )
        self.assertEqual(
            {item.skill_id for item in result.canonical_skills},
            {"fastapi"},
        )
        self.assertTrue(
            all(item.section == "Professional Experience" for item in result.unknown_candidates)
        )

    def test_skill_list_candidates_and_section_evidence_are_preserved(self):
        result = extract_resume_skills(
            "Skills\nPython, Rust\n\nProjects\nBuilt a JavaScript tool."
        )

        python = next(item for item in result.mentions if item.skill_id == "python")
        rust = next(item for item in result.unknown_candidates if item.surface_text == "Rust")
        javascript = next(item for item in result.mentions if item.skill_id == "javascript")

        self.assertEqual(python.section, "Skills")
        self.assertEqual(python.evidence_type, "listed_only")
        self.assertEqual(rust.section, "Skills")
        self.assertEqual(javascript.section, "Projects")
        self.assertEqual(javascript.evidence_type, "project_context")

    def test_bulleted_unknown_resume_skill_keeps_clean_source_phrase(self):
        result = extract_resume_skills("Skills\n\u2022 Rust\n")

        candidate = result.unknown_candidates[0]
        self.assertEqual(candidate.surface_text, "Rust")
        self.assertEqual(candidate.section, "Skills")
        self.assertEqual(candidate.status, "candidate")

    def test_unrecognized_resume_section_is_uncategorized(self):
        result = extract_resume_skills("Worked with Python on internal tools.")
        python = result.canonical_skills[0].mentions[0]

        self.assertEqual(python.section, "Uncategorized")
        self.assertEqual(python.evidence_type, "uncategorized")

    def test_resume_sections_keep_tools_certifications_training_and_projects_distinct(self):
        result = extract_resume_skills(
            "Skills\nPython, Java, C++, SQL\n"
            "Tools & Platforms\nGit, GitHub, Linux\n"
            "Certifications\nStructured Query Language | HackerRank\n"
            "MERN Stack Development training\nReact, Node.js\n"
            "Projects\nAI Powered QuizBot\nBuilt with Python and Flask.\n"
        )
        by_name = {}
        for mention in result.mentions:
            if mention.status == "recognized":
                by_name.setdefault(mention.canonical_name, []).append(mention)

        self.assertIn("Tools & Platforms", [item.section for item in by_name["Git"]])
        self.assertIn("Tools & Platforms", [item.section for item in by_name["GitHub"]])
        self.assertIn("Tools & Platforms", [item.section for item in by_name["Linux"]])
        self.assertIn("Certifications", [item.section for item in by_name["SQL"]])
        self.assertIn("Training", [item.section for item in by_name["React"]])
        self.assertTrue(all(item.section == "Projects" for item in by_name["Flask"]))
        self.assertTrue(any(item.section == "Projects" for item in by_name["Python"]))

    def test_unrecognized_title_heading_resets_previous_resume_section(self):
        result = extract_resume_skills(
            "Projects\nFirst project with Java.\nPersonal Interests:\nPython\n"
        )
        python = next(item for item in result.mentions if item.skill_id == "python")
        self.assertEqual(python.section, "Other / Unclassified")
        self.assertEqual(python.evidence_type, "uncategorized")

    def test_empty_text_and_text_without_skills_return_empty_results(self):
        self.assertEqual(extract_resume_skills("").mentions, ())
        self.assertEqual(
            extract_job_skills("Friendly team, creative environment.").mentions,
            (),
        )

    def test_unknown_job_phrase_is_preserved_as_a_candidate(self):
        result = extract_job_skills("Experience with Rust is useful.")

        self.assertEqual(len(result.unknown_candidates), 1)
        self.assertEqual(result.unknown_candidates[0].surface_text, "Rust")
        self.assertEqual(result.unknown_candidates[0].status, "candidate")
        self.assertEqual(result.unknown_candidates[0].requirement_class, "Contextual/Uncertain")

    def test_unknown_candidate_under_required_skills_keeps_requirement_label(self):
        result = extract_job_skills("Required Skills\n- Rust\n")

        candidate = result.unknown_candidates[0]
        self.assertEqual(candidate.surface_text, "Rust")
        self.assertEqual(candidate.requirement_class, "Required")
        self.assertEqual(candidate.classification_reason, "required_section_heading")

    def test_unbulleted_unknown_phrase_stays_inside_required_skills_list(self):
        result = extract_job_skills(
            "Required Qualifications & Skills\nRust Programming\n"
        )
        candidate = next(item for item in result.unknown_candidates if "Rust" in item.surface_text)

        self.assertEqual(candidate.requirement_class, "Required")
        self.assertEqual(candidate.section, "Required")

    def test_job_requirement_cues_and_section_headings(self):
        result = extract_job_skills(
            "Required Skills\nPython\n\nPreferred Qualifications\nSQL"
        )
        python = next(item for item in result.mentions if item.skill_id == "python")
        sql = next(item for item in result.mentions if item.skill_id == "sql")

        self.assertEqual(python.requirement_class, "Required")
        self.assertEqual(python.classification_reason, "required_section_heading")
        self.assertEqual(sql.requirement_class, "Preferred")
        self.assertEqual(sql.classification_reason, "preferred_section_heading")

    def test_neutral_job_headings_are_preserved_without_making_skills_required(self):
        headings = (
            "Programming & Data",
            "ML & Deep Learning Foundations",
            "Software Engineering Basics",
        )

        for heading in headings:
            with self.subTest(heading=heading):
                result = extract_job_skills(f"{heading}\nPython\n")
                python = next(item for item in result.mentions if item.skill_id == "python")
                self.assertEqual(python.section, "Contextual/Uncertain")
                self.assertEqual(python.section_heading, heading)
                self.assertEqual(python.requirement_class, "Contextual/Uncertain")

    def test_existing_job_heading_keeps_literal_heading_separate_from_class(self):
        result = extract_job_skills("Key Responsibilities\nPython\n")
        python = next(item for item in result.mentions if item.skill_id == "python")

        self.assertEqual(python.section, "Contextual/Uncertain")
        self.assertEqual(python.section_heading, "Key Responsibilities")

    def test_unknown_title_heading_resets_job_context_conservatively(self):
        result = extract_job_skills(
            "Preferred Qualifications\nPython\nResearch Environment\nSQL\n"
        )
        python = next(item for item in result.mentions if item.skill_id == "python")
        sql = next(item for item in result.mentions if item.skill_id == "sql")

        self.assertEqual(python.requirement_class, "Preferred")
        self.assertEqual(sql.requirement_class, "Contextual/Uncertain")
        self.assertEqual(sql.section_heading, "Research Environment")

    def test_title_cased_list_of_known_skills_does_not_reset_heading_context(self):
        result = extract_job_skills("Preferred Qualifications\nPython and SQL\n")

        self.assertEqual(
            {item.requirement_class for item in result.mentions},
            {"Preferred"},
        )
        self.assertTrue(
            all(item.section_heading == "Preferred Qualifications" for item in result.mentions)
        )

    def test_contextual_mentions_default_to_uncertain(self):
        result = extract_job_skills("Responsibilities\nUse Python to build internal tools.")
        python = result.canonical_skills[0].mentions[0]

        self.assertEqual(python.requirement_class, "Contextual/Uncertain")

    def test_explicit_qualification_phrases_classify_their_skills_as_required(self):
        result = extract_job_skills(
            "Solid proficiency in Python.\n"
            "Working knowledge of SQL.\n"
            "Strong grasp of statistics, probability, and linear algebra.\n"
            "Hands-on familiarity with scikit-learn and at least one deep learning framework.\n"
        )

        recognized = {item.skill_id: item for item in result.mentions if item.status == "recognized"}
        expected = {
            "python", "sql", "statistics", "probability", "linear-algebra",
            "scikit-learn", "deep-learning",
        }
        self.assertTrue(expected.issubset(recognized))
        for skill_id in expected:
            with self.subTest(skill_id=skill_id):
                self.assertEqual(recognized[skill_id].requirement_class, "Required")
        self.assertEqual(
            recognized["python"].classification_reason,
            "explicit_qualification_cue",
        )

    def test_preferred_language_overrides_qualification_wording(self):
        for text in (
            "Solid proficiency in Python is preferred.",
            "Solid proficiency in Python, which is preferred.",
            "Preferred Qualifications\nWorking knowledge of SQL.\n",
        ):
            with self.subTest(text=text):
                result = extract_job_skills(text)
                skill_id = "python" if "Python" in text else "sql"
                mention = next(item for item in result.mentions if item.skill_id == skill_id)
                self.assertEqual(mention.requirement_class, "Preferred")

    def test_negated_qualification_does_not_become_required(self):
        result = extract_job_skills("Working knowledge of SQL is not required.")
        sql = next(item for item in result.mentions if item.skill_id == "sql")

        self.assertEqual(sql.requirement_class, "Contextual/Uncertain")
        self.assertEqual(sql.classification_reason, "negated_requirement")

    def test_basic_exposure_is_not_required_without_formal_requirement_wording(self):
        for text in (
            "Basic exposure to Docker and cloud platforms.",
            "Required Skills\nBasic exposure to Docker and cloud platforms.\n",
        ):
            with self.subTest(text=text):
                result = extract_job_skills(text)
                recognized = [item for item in result.mentions if item.status == "recognized"]
                self.assertEqual(
                    {item.requirement_class for item in recognized},
                    {"Contextual/Uncertain"},
                )

    def test_basic_exposure_with_explicit_required_cue_is_required(self):
        result = extract_job_skills("Basic exposure to Docker is required.")
        docker = next(item for item in result.mentions if item.skill_id == "docker")

        self.assertEqual(docker.requirement_class, "Required")

    def test_conflicting_wording_defaults_to_uncertain(self):
        result = extract_job_skills("Python is required but preferred.")
        python = result.canonical_skills[0].mentions[0]

        self.assertEqual(python.requirement_class, "Contextual/Uncertain")
        self.assertEqual(python.classification_reason, "conflicting_requirement_cues")

    def test_negated_requirement_is_not_classified_as_required(self):
        result = extract_job_skills("Python is not required.")
        python = result.canonical_skills[0].mentions[0]

        self.assertEqual(python.requirement_class, "Contextual/Uncertain")
        self.assertEqual(python.classification_reason, "negated_requirement")

    def test_optional_requirement_is_not_classified_as_required(self):
        result = extract_job_skills("Required Skills\nPython is optional.")
        python = result.canonical_skills[0].mentions[0]

        self.assertEqual(python.requirement_class, "Contextual/Uncertain")

    def test_not_required_but_preferred_is_classified_as_preferred(self):
        result = extract_job_skills("Python is not required but preferred.")
        python = result.canonical_skills[0].mentions[0]

        self.assertEqual(python.requirement_class, "Preferred")
        self.assertEqual(python.classification_reason, "negated_required_but_preferred")

    def test_conflicting_requirements_for_separate_skills_are_scoped_by_clause(self):
        result = extract_job_skills("Python is required, SQL is preferred.")
        python = next(item for item in result.mentions if item.skill_id == "python")
        sql = next(item for item in result.mentions if item.skill_id == "sql")

        self.assertEqual(python.requirement_class, "Required")
        self.assertEqual(sql.requirement_class, "Preferred")

    def test_conjoined_requirement_list_applies_single_requirement_cue(self):
        result = extract_job_skills("Python and SQL are required.")

        self.assertEqual(
            {item.requirement_class for item in result.mentions},
            {"Required"},
        )

    def test_heading_and_wording_conflict_is_uncertain(self):
        result = extract_job_skills("Required Skills\nPython is preferred.")
        python = result.canonical_skills[0].mentions[0]

        self.assertEqual(python.requirement_class, "Contextual/Uncertain")
        self.assertEqual(
            python.classification_reason,
            "conflicting_heading_and_wording",
        )

    def test_long_padded_resume_lines_still_produce_non_empty_excerpts(self):
        padded = "Skills\n" + (" " * 180) + "Built backend APIs using Python, AWS, Git, GitHub, SQL, MySQL, JavaScript, and scikit-learn in production."
        result = extract_resume_skills(padded)
        recognized = {item.skill_id: item for item in result.mentions if item.status == "recognized"}

        for skill_id in ("python", "aws", "git", "github", "sql", "mysql", "javascript", "scikit-learn"):
            self.assertIn(skill_id, recognized)
            self.assertTrue(recognized[skill_id].context)
            self.assertIn(recognized[skill_id].surface_text, recognized[skill_id].context)

    def test_training_certificates_and_inline_headings_are_recognized(self):
        text = (
            "Skills: Python, HTML, CSS\n"
            "TECHNICAL TRAINING (2024)\n"
            "Practiced Django and REST API.\n"
            "CERTIFICATES - Coursera\n"
            "AWS Cloud Foundations\n"
            "Summary\n"
            "Aspiring Full Stack Developer\n"
            "Built projects with Git.\n"
        )
        result = extract_resume_skills(text)
        by_id = {item.skill_id: item for item in result.mentions if item.status == "recognized"}

        self.assertEqual(by_id["python"].section, "Skills")
        self.assertEqual(by_id["html"].section, "Skills")
        self.assertEqual(by_id["css"].section, "Skills")
        self.assertEqual(by_id["django"].section, "Training")
        self.assertEqual(by_id["rest-api"].section, "Training")
        self.assertEqual(by_id["aws"].section, "Certifications")
        self.assertEqual(by_id["git"].section, "Summary")

    def test_contextual_dsa_and_ml_recognize_domain_clues_only(self):
        good = extract_resume_skills(
            "Projects\nSolved DSA problems on LeetCode and built a supervised ML pipeline.\n"
        )
        good_ids = {s.skill_id for s in good.canonical_skills}
        self.assertEqual(good_ids, {"data-structures-algorithms", "machine-learning"})

        ambiguous = extract_resume_skills("Experience\nCollaborated with DSA and ML teams.\n")
        self.assertEqual(ambiguous.canonical_skills, ())
        self.assertEqual({c.surface_text for c in ambiguous.unknown_candidates}, {"DSA", "ML"})

    def test_strong_knowledge_good_understanding_and_hands_on_experience_classify_required(self):
        jd = (
            "Strong knowledge of Python.\n"
            "Good understanding of SQL.\n"
            "Hands-on experience with Django.\n"
            "Docker is good to have.\n"
        )
        result = extract_job_skills(jd)
        classes = {item.skill_id: item.requirement_class for item in result.mentions}
        self.assertEqual(classes["python"], "Required")
        self.assertEqual(classes["sql"], "Required")
        self.assertEqual(classes["django"], "Required")
        self.assertEqual(classes["docker"], "Preferred")

    def test_non_skill_criteria_and_soft_skills_stay_separate_from_technical_coverage(self):
        from assessment import assess_candidate
        from skills import extract_non_skill_criteria

        jd = (
            "Required Qualifications\n"
            "Solid proficiency in Python.\n"
            "Strong problem-solving skills, attention to detail, and time management.\n"
            "Strong debugging skills.\n"
            "Bachelor's degree in Computer Science.\n"
            "2+ years of software development experience.\n"
        )
        resume = (
            "Skills\nPython\n"
            "Highlights\nTime management and strong problem-solving across projects.\n"
        )
        job_res = extract_job_skills(jd)
        res_res = extract_resume_skills(resume)
        official = assess_candidate(job_res, res_res)
        criteria = extract_non_skill_criteria(jd, resume)

        self.assertEqual(official.coverage.required_count, 1)
        self.assertEqual(official.coverage.percentage, 100.0)
        self.assertEqual({m.skill_id for m in official.soft.required.matched}, {"problem-solving", "time-management"})
        self.assertEqual({m.skill_id for m in official.soft.required.missing}, {"attention-to-detail"})
        self.assertAlmostEqual(official.soft.coverage.percentage, 2 / 3 * 100)
        self.assertTrue(any("Bachelor's degree" in item.text for item in criteria.education_requirements))
        self.assertTrue(any("2+ years" in item.text for item in criteria.experience_requirements))
        self.assertIn("debugging", {c.surface_text.lower() for c in job_res.unknown_candidates})

    def test_project_subheadings_and_tech_stack_lines_do_not_drop_to_unclassified(self):
        text = (
            "=== PROJECTS ===\n"
            "E-Commerce Platform:\n"
            "Tech Stack: Python, Django\n"
            "Education and Training\n"
            "B.Tech in Computer Science\n"
        )
        result = extract_resume_skills(text)
        by_id = {m.skill_id: m for m in result.mentions if m.status == "recognized"}
        self.assertEqual(by_id["python"].section, "Projects")
        self.assertEqual(by_id["django"].section, "Projects")

    def test_skills_subheadings_and_header_links_keep_accurate_resume_sections(self):
        text = (
            "Abhinav Sharma\n"
            "abhinav@example.com | GitHub | LinkedIn\n"
            "SKILLS\n"
            "Languages: Python, C++, JavaScript\n"
            "Web Technologies: HTML, CSS\n"
            "Frameworks: Django\n"
            "Tools: Git\n"
            "TRAINING\n"
            "Data Structures & Algorithms\n"
            "PROJECTS\n"
            "ML-Based Route Optimization\n"
            "Coding Profiles\n"
            "GitHub\n"
            "Spoken Languages\n"
            "English, Hindi\n"
        )
        result = extract_resume_skills(text)
        by_id = {}
        for m in result.mentions:
            if m.status == "recognized":
                by_id.setdefault(m.skill_id, []).append(m)

        for sid in ("python", "cpp", "javascript", "html", "css", "django", "git"):
            self.assertIn("Skills", [m.section for m in by_id[sid]], sid)
        self.assertNotIn("Other / Unclassified", [m.section for m in by_id["github"]])
        self.assertIn("Profiles & Links", [m.section for m in by_id["github"]])
        self.assertIn("Training", [m.section for m in by_id["data-structures-algorithms"]])
        self.assertIn("Projects", [m.section for m in by_id["machine-learning"]])

    def test_ml_based_route_optimization_and_ai_ml_normalize_without_duplicates(self):
        text = (
            "Skills\nAI & ML\n"
            "Projects\nML-Based Route Optimization engine.\n"
            "Implemented Machine Learning classification models.\n"
            "Notes\nAdded 500 ml of water in chemistry lab.\n"
        )
        result = extract_resume_skills(text)
        ml_skills = [s for s in result.canonical_skills if s.skill_id == "machine-learning"]
        self.assertEqual(len(ml_skills), 1)
        self.assertEqual(ml_skills[0].canonical_name, "Machine Learning")
        self.assertEqual(len(ml_skills[0].mentions), 3)
        self.assertEqual(
            {m.section for m in ml_skills[0].mentions},
            {"Skills", "Projects"},
        )
        self.assertFalse(any(m.surface_text.lower() == "ml" and "500" in m.context for m in result.mentions))

    def test_broad_job_phrases_stay_outside_official_skills_as_broad_requirements(self):
        jd = "Required Qualifications\nPython is required.\nGood understanding of web development concepts.\n"
        result = extract_job_skills(jd)
        self.assertEqual([s.skill_id for s in result.canonical_skills], ["python"])
        broad = [c for c in result.unknown_candidates if "web development concepts" in c.surface_text.lower()]
        self.assertEqual(len(broad), 1)
        self.assertEqual(broad[0].review_reason, "broad_technical_requirement")
