## Local Service Boundaries & Data Ownership

* **`[Mandatory]`** All browser UI requests must go through the `/api/v1/` HTTP boundary; never bypass the service layer to read or mutate local persistence files directly.
* **`[Recommended]`** Keep domain errors mapped to explicit HTTP status codes and structured JSON error payloads (`code`, `message`, `request_id`).
