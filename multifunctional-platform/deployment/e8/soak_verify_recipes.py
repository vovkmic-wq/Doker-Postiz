"""Bind the independently replayed recipe projection to the native Hub draft."""

import json
from soak_c05_reader import open_store
from soak_profile_evidence import matches_document, parser_for, result, stores
from soak_recipe_projection import project_recipe, render


def verify(args):
    with (stores(args, "recipes", "state", "events") as (dbs, record, settings, pin, material, epoch),
          open_store(args.token_file) as store):
        recipe, grant, external, published, proof = project_recipe(dbs["state"],dbs["events"],store,record,
            workflow_id=args.workflow_id,observation_id=args.observation_id,candidate_path=args.candidate_file,
            instance=args.instance,epoch=epoch)
        if (settings.source(material.source_id)["endpoint"] != grant["url"] or material.url != recipe["source"]["url"]
                or material.title != recipe["title"] or material.external_id != external or material.published_at != published
                or not matches_document(material, pin, render(recipe))):
            raise ValueError("SOAK_RECIPE_DRAFT_CONTENT_MISMATCH")
        return result(args,"recipes",pin,material,proof)


if __name__ == "__main__":
    parser = parser_for("recipes", ("observation-id", "workflow-id"),
                        ("state-dsn-file", "events-dsn-file", "candidate-file", "token-file"))
    print(json.dumps(verify(parser.parse_args()),sort_keys=True))
