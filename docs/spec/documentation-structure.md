# Documentation structure

## Problem statement

The repository README describes engtest and its development setup. There is no
documentation index to help readers find guidance for using engtest or
contributors find guidance for working on the project.

## Solution

Create a documentation index with dedicated user and developer sections and a
glossary that both audiences can use.

## User stories

1. As an engtest user, I want a dedicated starting point, so that I can find
   guidance on using the project.
2. As a contributor, I want development setup and checks in one place, so that I
   can get a checkout ready and verify my changes.
3. As a documentation contributor, I want guidance on where to add pages, so
   that readers can find material written for them.
4. As a reader, I want one shared glossary, so that I know where to look for
   project terminology as it is defined.

## Implementation decisions

- Link the repository README to a documentation index with links to both
  audience guides and the glossary.
- Use the user guide for installation, usage, and troubleshooting. Describe the
  current project status using the available package and source.
- Use the developer guide for local setup, checks, builds, and contribution
  references. Move the existing development instructions there.
- Start the shared glossary with no entries.

## Testing decisions

- Follow the links from the repository README to each guide and the glossary.
- Check relative links and verify the developer commands against repository
  configuration.

## Out of scope

A documentation site and new runner functionality.
