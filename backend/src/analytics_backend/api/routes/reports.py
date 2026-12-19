from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from analytics_backend.agents.business_report.html import REPORT_STYLE_HASH, render_html
from analytics_backend.agents.business_report.report import trace
from analytics_backend.api.dependencies import get_user
from analytics_backend.schemas.uc11 import BusinessReport
from analytics_backend.services.errors import not_found

router = APIRouter()


@router.get('/reports/{report_id}/html', response_class=HTMLResponse)
def report_html(report_id: UUID, request: Request, user=Depends(get_user)):
    rid = str(report_id)
    view = request.app.state.repo.run(str(user['id']), rid, request.state.request_id)
    report = (view['result'] or {}).get('business_report')
    if not report:
        raise not_found()
    with trace(rid, 'html'):
        html = render_html(BusinessReport.model_validate(report))
    return HTMLResponse(html, headers={
        'Cache-Control': 'private, no-store',
        'Content-Security-Policy': f"default-src 'none'; style-src 'sha256-{REPORT_STYLE_HASH}'; sandbox",
        'X-Content-Type-Options': 'nosniff',
    })

