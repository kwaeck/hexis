# Vue 3 and TypeScript

## Project setup

Extend the maintained application. Read its package manifest, lockfile, engine constraints and scripts before choosing tools. For a new application, start with the smallest agreed Vue setup. Vite is a useful default for a client-rendered application. Document any required templates and private registries in the project.

## Components

Use single-file components and the Composition API with typed props and emits. Prefer existing controls, slots and composition over new flags. Separate data loading from presentation when they change independently. Keep state local unless it spans views. Give list items stable identities.

## Service boundary

Use the project's service client, authentication and session conventions. Validate untrusted responses at the boundary. Propagate cancellation and distinguish unavailable, forbidden and empty results. Keep secrets out of client bundles. Require explicit project guidance before adding external authentication or error reporting.

## Styling and interaction

Reuse typography, spacing, colours and focus styles from the application. Use scoped styles or its existing naming convention. Preserve accessible names, keyboard operation, reduced motion and legible contrast. Label icon-only actions. Keep essential controls usable at narrow widths and increased zoom.

## Language and state

Use existing translation keys and locale-aware formatting in multilingual projects. Prefer computed values over synchronised copies. Keep transient form state out of persistent stores. Validate route parameters and handle stale links. Use Pinia for shared client state where already adopted.

## Verification

Use the repository's type checker, lint, build and test scripts. Exercise populated, loading, empty, failed and disabled states. Test keyboard and focus behaviour in a browser. Verify that async responses cannot overwrite newer edits. Record what could not be exercised.
