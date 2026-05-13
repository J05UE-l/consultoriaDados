import logging
from fastapi import FastAPI, Depends
from fastapi.responses import JSONResponse
from pydantic import ValidationError as PydanticValidationError

from config import Settings
from models.config import RunConfig
from models.validators import validate_business_rules, ValidationError as BizValidationError
from initializer import initialize_run, RunAlreadyExistsError
from trigger import trigger_scraping_service, TriggerError


def get_settings() -> Settings:
    return Settings()


app = FastAPI(title="Config Service")


@app.post("/config/run", status_code=202)
async def config_run(payload: RunConfig, settings: Settings = Depends(get_settings)):
    logging.basicConfig(level=settings.log_level)
    logger = logging.getLogger(__name__)

    try:
        validate_business_rules(payload)
    except BizValidationError as e:
        return JSONResponse(status_code=422, content={"detail": str(e)})

    try:
        initialize_run(payload, base_path=settings.output_base_path)
    except RunAlreadyExistsError as e:
        return JSONResponse(status_code=409, content={"detail": str(e)})

    try:
        await trigger_scraping_service(
            run_id=payload.run_id,
            url=settings.scraping_service_url,
            max_retries=settings.trigger_retry_count,
        )
    except TriggerError as e:
        return JSONResponse(status_code=503, content={"detail": str(e)})

    logger.info("Run %s initialized and scraping service triggered", payload.run_id)
    return {"run_id": payload.run_id, "status": "accepted"}
