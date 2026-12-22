"""Projection and ranking accuracy reports over the authenticated tenant's scored ledger."""
from math import sqrt
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.predictions import PredictionRow,PredictionOutcomeRow
from app.services.prediction_corrections import effective_actual_value

def _rows(session,owner_id,season,week,season_type,league_id,position,prediction_type):
    q=select(PredictionRow,PredictionOutcomeRow).join(PredictionOutcomeRow,PredictionOutcomeRow.prediction_id==PredictionRow.id).where(PredictionRow.owner_id==owner_id,PredictionRow.season==season,PredictionRow.season_type==season_type,PredictionRow.prediction_type==prediction_type)
    if week is not None:q=q.where(PredictionRow.week==week)
    if league_id is not None:q=q.where(PredictionRow.league_id==league_id)
    if position is not None:q=q.where(PredictionRow.position==position)
    return session.execute(q).all()

def projection_accuracy_report(session:Session,*,owner_id:str,season:int,week:int|None=None,season_type:str="REG",league_id:str|None=None,position:str|None=None)->dict:
    rows=_rows(session,owner_id,season,week,season_type,league_id,position,"projection")
    actuals=[effective_actual_value(session,outcome=o) for p,o in rows]
    errors=[abs(float(p.predicted_value)-actual) for (p,o),actual in zip(rows,actuals)]
    squared=[(float(p.predicted_value)-actual)**2 for (p,o),actual in zip(rows,actuals)]
    return {"scored_predictions":len(rows),"mean_absolute_error":round(sum(errors)/len(errors),4) if errors else None,"root_mean_squared_error":round(sqrt(sum(squared)/len(squared)),4) if squared else None,"mean_signed_error":round(sum(float(p.predicted_value)-actual for (p,o),actual in zip(rows,actuals))/len(rows),4) if rows else None,"filters":{"season":season,"week":week,"season_type":season_type,"league_id":league_id,"position":position}}

def ranking_accuracy_report(session:Session,*,owner_id:str,season:int,week:int|None=None,season_type:str="REG",league_id:str|None=None,position:str|None=None,top_k:int=5)->dict:
    rows=_rows(session,owner_id,season,week,season_type,league_id,position,"ranking")
    ordered=sorted(rows,key=lambda pair:pair[0].predicted_value,reverse=True)
    hits=sum(1 for p,o in ordered[:top_k] if effective_actual_value(session,outcome=o)>0)
    xs=[float(p.predicted_value) for p,o in rows];ys=[effective_actual_value(session,outcome=o) for p,o in rows]
    corr=None
    if len(xs)>=2:
        mx=sum(xs)/len(xs);my=sum(ys)/len(ys)
        den=sqrt(sum((x-mx)**2 for x in xs)*sum((y-my)**2 for y in ys))
        corr=round(sum((x-mx)*(y-my) for x,y in zip(xs,ys))/den,4) if den else None
    return {"scored_predictions":len(rows),"top_k":top_k,"top_k_positive_outcome_rate":round(hits/min(top_k,len(ordered)),4) if ordered else None,"pearson_correlation":corr,"calibration":"correlation_is_descriptive_not_probability_calibration"}
