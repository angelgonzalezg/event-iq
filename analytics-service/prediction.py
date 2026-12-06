import logging
import oracledb

import numpy as np
import pandas as pd

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sklearn.linear_model import LinearRegression

from eda import revenue_by_event_df

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/analytics", tags=["revenue prediction"])

# The response model for the revenue forecast endpoint
class RevenueForecast(BaseModel):
    capacity: int
    estimated_revenue: float
    trained_on_events: int

# Filter to events that sold tickets, excluding events with no sales
def sold_events() -> pd.DataFrame:
    df = revenue_by_event_df()

    return df[df["tickets_sold"] > 0]

# Forecast revenue for a given capacity using a linear regression model trained on past events with sales
def forecast_revenue(events:pd.DataFrame, capacity:int) -> dict:
    if len(events) < 2 or events["capacity"].nunique() < 2: # The model needs at least two events with different capacities to make a prediction
        raise ValueError("Not enough events with sales")
    model = LinearRegression().fit(events[["capacity"]].to_numpy(), events["revenue"].to_numpy()) # The model use capacity to predict revenue
    estimate = float(model.predict(np.array([[capacity]]))[0]) 
    return {
        "capacity": int(capacity), "estimated_revenue": round(max(estimate, 0.0), 2), "trained_on_events": int(len(events)),
    }

# GET endpoint that checks errors and returns revenue forecast
@router.get("/revenue-forecast", response_model=RevenueForecast)
def revenue_forecast(capacity:int = Query(gt=0, description = "Seats of the planned event, must be greater than 0")):
    try:
        events = sold_events()
    except (oracledb.Error, KeyError, pd.errors.DatabaseError):
        logger.exception("Revenue forecast failed: database unavailable")
        raise HTTPException(status_code=503, detail="The database is unavailable.")
    try:
        return forecast_revenue(events, capacity)
    except ValueError:
        raise HTTPException(status_code=503, detail="Not enough events with sales to estimate revenue")