# api-worker/src/worker.py
# HTTP Worker — reads price_drops from D1 and returns JSON
# TODO: implement filtering by postcode, property_type, min_percent

from workers import WorkerEntrypoint, Response
import json


class ApiWorker(WorkerEntrypoint):
    async def fetch(self, request, env, ctx):
        """Handle incoming HTTP requests."""
        url = request.url
        path = url.split("?")[0].rstrip("/").split("/")[-1]

        if path == "health":
            return Response.json({"status": "ok"})

        if path == "drops" or path == "":
            # TODO: parse query params for filtering
            # TODO: query price_drops table with filters
            # TODO: return paginated JSON response
            return Response.json({
                "drops": [],
                "total": 0,
                "limit": 50,
                "offset": 0,
                "message": "Not yet implemented"
            })

        return Response.json({"error": "Not found"}, status=404)
