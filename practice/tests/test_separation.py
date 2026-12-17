"""The practice is the platform's and no school's: it lives in the public schema, imports
no school's model, and a practice request touches no school's schema or table, with no
school context and no login (`docs/cbt-practice.md`, "Separation")."""

import ast
import re
from pathlib import Path
from unittest import mock

from django.apps import apps
from django.conf import settings
from django.db import connection
from django.test.utils import CaptureQueriesContext

from practice.tests.fixtures import SITE, SchoolSetUp, bank
from website.tests.test_homepage import SiteSetUp

PRACTICE = Path(settings.BASE_DIR) / "practice"
#: The apps whose tables are in each school's schema and nowhere else.
TENANT_ONLY = [app for app in settings.TENANT_APPS if app not in settings.SHARED_APPS]
MOCK = "use-of-english,physics,chemistry,biology"


def tenant_tables():
    return {
        model._meta.db_table
        for model in apps.get_models(include_auto_created=True)
        if model._meta.app_config.name in TENANT_ONLY
    }


def practice_requests(client, host=SITE):
    """Every kind of request the practice answers: the pages, a paper of each kind, and both counts."""
    yield client.get("/tools/cbt-practice/", HTTP_HOST=host)
    yield client.get("/tools/cbt-practice/mock/", HTTP_HOST=host)
    yield client.get("/tools/cbt-practice/biology/", HTTP_HOST=host)
    yield client.get("/tools/cbt-practice/paper/?mode=subject&subjects=biology", HTTP_HOST=host)
    yield client.get(f"/tools/cbt-practice/paper/?mode=mock&subjects={MOCK}", HTTP_HOST=host)
    for event in ("started", "finished"):
        yield client.post(
            "/tools/cbt-practice/count/", {"event": event, "mode": "subject", "subjects": ["biology"]},
            content_type="application/json", HTTP_HOST=host,
        )


class ThePracticeIsInThePublicSchemaTests(SchoolSetUp):
    def test_the_app_is_shared_and_never_a_tenants(self):
        self.assertIn("practice", settings.SHARED_APPS)
        self.assertNotIn("practice", settings.TENANT_APPS)

    def test_its_tables_are_in_public_and_not_in_a_schools_schema(self):
        tables = {"practice_practicequestion", "practice_practicecount"}
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT table_schema, table_name FROM information_schema.tables WHERE table_name = ANY(%s)",
                [sorted(tables)],
            )
            found = set(cursor.fetchall())
        self.assertEqual(found, {("public", t) for t in tables})
        self.assertNotIn(self.school.schema_name, {schema for schema, _ in found})


class ThePracticeImportsNoSchoolModelTests(SchoolSetUp):
    def test_no_module_of_the_practice_imports_a_tenant_app(self):
        tenant_roots = {app.split(".")[0] for app in TENANT_ONLY}
        checked = 0
        for file in PRACTICE.rglob("*.py"):
            tree = ast.parse(file.read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    names = [node.module]
                else:
                    continue
                for name in names:
                    checked += 1
                    with self.subTest(file=file.name, imports=name):
                        self.assertNotIn(name.split(".")[0], tenant_roots)
        self.assertGreater(checked, 20)
        self.assertTrue(TENANT_ONLY, "there are tenant apps to keep out")

    def test_every_model_it_defines_is_its_own_and_shared(self):
        for model in apps.get_app_config("practice").get_models():
            self.assertNotIn(model._meta.app_label, TENANT_ONLY)


class APracticeRequestTouchesNoTenantSchemaTests(SchoolSetUp):
    """With a school on the platform, and its schema there to be touched, nothing touches it."""

    def setUp(self):
        super().setUp()
        for subject in ("use-of-english", "physics", "chemistry", "biology"):
            bank(subject, live=3, draft=1)

    def test_no_query_names_a_schools_schema_or_table_and_the_connection_stays_public(self):
        schema_calls = []
        real_tenant, real_schema = connection.set_tenant, connection.set_schema

        def record_tenant(tenant, *a, **k):
            schema_calls.append(tenant.schema_name)
            return real_tenant(tenant, *a, **k)

        def record_schema(schema_name, *a, **k):
            schema_calls.append(schema_name)
            return real_schema(schema_name, *a, **k)

        tables = tenant_tables()
        self.assertIn("cbt_test", tables, "the control: the CBT tables are a school's")
        with mock.patch.object(connection, "set_tenant", record_tenant), \
                mock.patch.object(connection, "set_schema", record_schema), \
                CaptureQueriesContext(connection) as queries:
            for response in practice_requests(self.client):
                with self.subTest(path=response.request["PATH_INFO"]):
                    self.assertIn(response.status_code, (200, 204))
                    self.assertEqual(connection.schema_name, "public")
                    self.assertIsNone(getattr(response.wsgi_request, "tenant", None))
        self.assertTrue(queries.captured_queries)
        for query in queries.captured_queries:
            sql = query["sql"]
            self.assertNotIn(self.school.schema_name, sql)
            for table in re.findall(r'(?:FROM|JOIN|INTO|UPDATE)\s+"([a-z0-9_]+)"', sql):
                self.assertNotIn(table, tables, sql)
        self.assertEqual({name for name in schema_calls if name != "public"}, set(), schema_calls)

    def test_the_tables_a_practice_request_reads_are_the_practices_and_the_hosts(self):
        with CaptureQueriesContext(connection) as queries:
            list(practice_requests(self.client))
        used = {t for q in queries.captured_queries for t in re.findall(r'(?:FROM|JOIN|INTO|UPDATE)\s+"([a-z0-9_]+)"', q["sql"])}
        # The host is looked up in the platform's own list of domains and schools (django-tenants'
        # allowlist, in the public schema); the rest is the practice's own.
        self.assertLessEqual(
            used, {"schools_domain", "schools_school", "practice_practicequestion", "practice_practicecount"}, used
        )
        self.assertIn("practice_practicequestion", used)


class APictureIsThePlatformsTooTests(SchoolSetUp):
    """A question's picture is a stored file in the public schema, looked up there and only there."""

    def test_the_paper_and_the_picture_read_public_files_and_nothing_of_a_schools(self):
        from practice import pictures
        from practice.tests.test_pictures import png

        key = pictures.store(pictures.Picture("cell.png", png()), by=None)
        q = bank("biology", live=1)["live"][0]
        q.stem_image, q.stem_image_alt = key, "A cell"
        q.save()
        tables = tenant_tables()
        with CaptureQueriesContext(connection) as queries:
            paper = self.client.get("/tools/cbt-practice/paper/?mode=subject&subjects=biology", HTTP_HOST=SITE)
            sent = self.client.get(pictures.url(key), HTTP_HOST=SITE)
        self.assertEqual((paper.status_code, sent.status_code), (200, 200))
        self.assertEqual(connection.schema_name, "public")
        used = {t for q in queries.captured_queries for t in re.findall(r'(?:FROM|JOIN|INTO|UPDATE)\s+"([a-z0-9_]+)"', q["sql"])}
        self.assertLessEqual(
            used, {"schools_domain", "schools_school", "practice_practicequestion", "files_storedfile"}, used
        )
        self.assertIn("files_storedfile", used)
        for query in queries.captured_queries:
            self.assertNotIn(self.school.schema_name, query["sql"])
            self.assertFalse(set(re.findall(r'"([a-z0-9_]+)"', query["sql"])) & tables, query["sql"])
            if "files_storedfile" in query["sql"]:
                self.assertIn("\"schema_name\" = 'public'", query["sql"], "a file is looked up in public only")


class NoSchoolAndNoLoginTests(SiteSetUp):
    """A platform with no school at all: the practice works the same, and asks nobody to sign in."""

    def test_every_practice_request_answers_with_no_school_and_no_session(self):
        bank("biology", live=3)
        for subject in ("use-of-english", "physics", "chemistry"):
            bank(subject, live=2, start=100)
        for response in practice_requests(self.client):
            with self.subTest(path=response.request["PATH_INFO"]):
                self.assertIn(response.status_code, (200, 204))
                self.assertEqual(list(response.cookies), [], "no cookie of any kind")
                self.assertFalse(response.wsgi_request.user.is_authenticated)
