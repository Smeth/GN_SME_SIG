"""One eligibility rule for dated registers and targeted monthly reads."""
from sme_gend.services.temporal_events import eligibility
from sme_gend.repositories.monthly_write_guard import revision_sql,token_from_row
from sme_gend.models.numerique_satellite import MissionDetail,MaladeDetail,DeserteurDetail,StageDetail
from sme_gend.models.agent_evenement import AgentCongeRow
from sme_gend.services.agent_conge_service import CONGE_TYPE_LABELS


def _text(value):
    if value is None:return None
    return value.isoformat() if hasattr(value,'isoformat') else str(value)


def _overdue_conge_rows(repo, cur, month, legacy_id):
    from sme_gend.services.mysql_import_period import first_day_of_month,last_day_of_month
    from sme_gend.services.numerique_padmin import PADMIN_CONGE_ADMIN
    from sme_gend.services.membership_scope import visible_agent_clause

    start_of_month=first_day_of_month(month)
    end_of_month=last_day_of_month(month)
    visible,visible_params=visible_agent_clause(
        repo._settings,cursor=cur,agent_column='e.agent_id',month=month
    )
    where=("e.date_fin<%s AND e.date_debut<=%s AND EXISTS ("
           "SELECT 1 FROM carriere_situation c WHERE c.agent_id=e.agent_id "
           "AND c.sme_periode_id=(SELECT id FROM sme_periode WHERE annee_mois=%s LIMIT 1) "
           # Tout congé = position CongéAdmin (quel que soit le type de la fiche).
           "AND c.position_admin_libelle=%s)")
    params=[start_of_month,end_of_month,month,PADMIN_CONGE_ADMIN]
    where+=visible
    params.extend(visible_params)
    if legacy_id is not None:
        aid=repo._agent_id(cur,legacy_id)
        if not aid:return []
        where+=' AND e.agent_id=%s'
        params.append(aid)
    cur.execute(
        'SELECT a.legacy_access_id,e.type_conge_code,e.date_debut,e.date_fin,'
        'e.quota_jours,e.observation,p.annee_mois,e.source_code,e.id,e.lieu '
        'FROM agent_conge e JOIN agent a ON a.id=e.agent_id '
        'LEFT JOIN sme_periode p ON p.id=e.sme_periode_id WHERE '+where+
        ' ORDER BY e.date_debut DESC,e.id DESC',
        tuple(params),
    )
    out=[]
    for r in cur.fetchall():
        key=str(legacy_id if legacy_id is not None else r[0] or '').strip()
        if not key:continue
        code=str(r[1])
        out.append((key,AgentCongeRow(type_conge=code,type_label=CONGE_TYPE_LABELS.get(code,code),
            date_debut=_text(r[2]),date_fin=_text(r[3]),
            quota_jours=f'{r[4]:.1f}' if r[4] is not None else None,
            observation=_text(r[5]),periode_sme=_text(r[6]),source_code=_text(r[7]),id=int(r[8]),
            lieu=_text(r[9]))))
    return out


def load_details(repo,family,*,legacy_id=None,type_code=None,by_type=False):
    specs={
        'mission':('agent_mission','date_debut','date_fin','e.nature_libelle,e.lieu,e.reference_dossier,e.date_debut'),
        'malade':('agent_malade','date_debut','date_fin','e.date_debut,e.pathologie,e.observation'),
        'desertion':('agent_desertion','date_desertion',None,'e.date_desertion,e.reference_dossier'),
        'stage':('parcours_stage','date_debut','date_fin','e.nature_libelle,e.lieu,e.observation,e.date_debut,e.date_fin,e.reference_dossier,e.session,e.periode_access'),
        'conge':('agent_conge','date_debut','date_fin','e.type_conge_code,e.date_debut,e.date_fin,e.quota_jours,e.observation,p.annee_mois,e.source_code,e.lieu'),
    }
    table,start,end,fields=specs[family]
    with repo._connect(read_only=True) as conn:
        with conn.cursor() as cur:
            manual="e.source_code='saisie'" if family=='conge' else None
            where,params=eligibility(repo._settings,cur,'e',start,end,manual=manual)
            from sme_gend.services.membership_scope import visible_agent_clause
            visible, visible_params = visible_agent_clause(repo._settings, cursor=cur, agent_column='e.agent_id')
            where += visible
            params += visible_params
            if legacy_id is not None:
                aid=repo._agent_id(cur,legacy_id)
                if not aid:return {}
                where+=' AND e.agent_id=%s';params+= (aid,)
            if type_code:
                where+=' AND e.type_stage_code=%s';params+=(type_code,)
            version=f',e.sme_periode_id,{revision_sql(table)}' if family!='conge' else ''
            cur.execute(f'SELECT a.legacy_access_id,{fields},e.id{version} FROM {table} e JOIN agent a ON a.id=e.agent_id LEFT JOIN sme_periode p ON p.id=e.sme_periode_id WHERE {where} ORDER BY e.{start} DESC,e.id DESC',params)
            result={}
            for r in cur.fetchall():
                key=str(legacy_id if legacy_id is not None else r[0] or '').strip()
                if not key:continue
                if family=='mission':detail=MissionDetail(*map(_text,r[1:5]),write_token=token_from_row(r,5))
                elif family=='malade':detail=MaladeDetail(*map(_text,r[1:4]),write_token=token_from_row(r,4))
                elif family=='desertion':detail=DeserteurDetail(_text(r[1]),reference_dossier=_text(r[2]),write_token=token_from_row(r,3))
                elif family=='stage':
                    # Période : dates jj/mm/aaaa, ou texte Access quand les dates n'en sont
                    # que les bornes de repli. « observation » (r[3]) reste la note, jamais la période.
                    from sme_gend.services.stage_period_text import stage_display_period
                    detail=StageDetail(_text(r[1]),_text(r[2]),stage_display_period(r[4],r[5],r[8]),
                                       reference_dossier=_text(r[6]),session=_text(r[7]),write_token=token_from_row(r,9))
                else:
                    if by_type:key=(key,str(r[1]))
                    detail=AgentCongeRow(type_conge=str(r[1]),type_label=CONGE_TYPE_LABELS.get(r[1],str(r[1])),
                        date_debut=_text(r[2]),date_fin=_text(r[3]),quota_jours=f'{r[4]:.1f}' if r[4] is not None else None,
                        observation=_text(r[5]),periode_sme=_text(r[6]),source_code=_text(r[7]),id=int(r[9]),
                        lieu=_text(r[8]))
                result.setdefault(key,detail)
            if family=='conge' and not by_type:
                from sme_gend.config.liste_generale_scope import resolve_export_mois
                from sme_gend.services.sme_month_closure import canonical_sme_mois_yyyy_mm
                month=canonical_sme_mois_yyyy_mm(resolve_export_mois(repo._settings) or '')
                if month:
                    for key,detail in _overdue_conge_rows(repo,cur,month,legacy_id):
                        current=result.get(key)
                        if current is None or current.type_conge!=detail.type_conge:
                            result[key]=detail
            return result


def load_positions(repo):
    from sme_gend.config.liste_generale_scope import resolve_export_mois
    from sme_gend.services.sme_month_closure import canonical_sme_mois_yyyy_mm
    from sme_gend.services.mysql_import_period import first_day_of_month,last_day_of_month
    month=canonical_sme_mois_yyyy_mm(resolve_export_mois(repo._settings) or '')
    if not month:return {}
    with repo._connect(read_only=True) as conn:
        with conn.cursor() as cur:
            from sme_gend.services.membership_scope import visible_agent_clause
            visible, params = visible_agent_clause(repo._settings, cursor=cur, agent_column='e.agent_id', month=month)
            query="SELECT a.legacy_access_id,e.position_admin,e.date_debut,e.date_fin,e.lieu,e.reference_decision,e.observation,e.mois_sme,e.autorite FROM agent_position_event e JOIN agent a ON a.id=e.agent_id WHERE e.date_debut<=%s AND (e.date_fin IS NULL OR e.date_fin>=%s) AND (e.reference_decision IS NULL OR e.reference_decision NOT LIKE 'sgi:auto:%%') ORDER BY e.date_debut DESC,e.id DESC"
            head, order = query.rsplit(' ORDER BY ', 1)
            cur.execute(head + visible + ' ORDER BY ' + order,
                        (last_day_of_month(month),first_day_of_month(month)) + params)
            result={}
            for legacy,label,start,end,place,reference,obs,owner,autorite in cur.fetchall():
                key=(str(legacy),str(label).strip().casefold().replace(' ',''))
                result.setdefault(key,(start,end,place,None if (reference or '').startswith('sgi:auto:') else reference,obs,autorite))
            return result
