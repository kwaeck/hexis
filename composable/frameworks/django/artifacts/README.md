# Python Django — Artifacts

Reference patterns for maintainable Django applications.

## Available Artifacts

* [app-service-and-migration-pattern.md](app-service-and-migration-pattern.md): Service & selector separation, `@transaction.atomic` + `transaction.on_commit`, N+1-free QuerySets with `django_assert_num_queries`, and safe expand-and-contract migrations.
