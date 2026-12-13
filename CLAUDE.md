## Project docs
- Product Requirements Document (PRD): docs/Recipe_App_PRD.md
- Roadmap: docs/Recipe_Keeper_V2_Roadmap.md

Read both before starting any feature. If either is missing, stop and ask.
A feature has shipped only when it is merged, deployed and verified.
Update both docs then, as part of the same task.

## Hosting
recipes.jenb-ops.dev is served by this folder's running containers, using the real database.
Rebuilding `web` changes the live site, so ask first. Test in a separate Compose project.
