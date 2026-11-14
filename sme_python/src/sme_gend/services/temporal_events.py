"""Shared date ownership, monthly eligibility and position projection."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import timedelta
from functools import wraps
from inspect import signature
from types import SimpleNamespace

from sme_gend.services.access_date_parse import parse_access_date
from sme_gend.services.mysql_import_period import first_day_of_month, last_day_of_month, ensure_sme_periode
from sme_gend.services.sme_month_closure import canonical_sme_mois_yyyy_mm
from sme_gend.services.sme_editing_policy import is_statut_ferme
from sme_gend.repositories.mysql_connection import MySQLConnection

POSITION_SCOPE=ContextVar('temporal_position_scope',default=None)
PERIOD_OVERRIDE=ContextVar('temporal_period_override',default=None)
TABLES={'agent_mission':('date_debut','date_fin','Mission'),
        'agent_malade':('date_debut','date_fin','Malade'),
        'agent_desertion':('date_desertion',None,'Déserteur'),
        'parcours_stage':('date_debut','date_fin',None),
        'agent_conge':('date_debut','date_fin',None)}


def periods(cur,*,lock=True):
    cur.execute('SELECT id,annee_mois,statut FROM sme_periode'+(' FOR SHARE' if lock else ''))
    return [(pid,canonical_sme_mois_yyyy_mm(str(month)),status) for pid,month,status in cur.fetchall()]


def event_period(cur,stamp):
    stamp=parse_access_date(stamp)
    if stamp is None: return None
    month=stamp.strftime('%Y-%m')
    matches=[(pid,status) for pid,m,status in periods(cur) if m==month]
    if len(matches)>1: raise ValueError(f'Plusieurs périodes correspondent à {month} ; vérifiez le catalogue des mois.')
    if matches: return matches[0][0]
    return ensure_sme_periode(cur.connection,month,statut='Préparé')


def eligibility(settings,cur,alias,start,end,*,period_col='sme_periode_id',manual=None):
    from sme_gend.config.liste_generale_scope import resolve_export_mois
    month=canonical_sme_mois_yyyy_mm(resolve_export_mois(settings) or '')
    if not month: return '1=1',()
    rows=periods(cur,lock=False)
    ids=[pid for pid,m,status in rows if m==month]
    owned=f'{alias}.{period_col} IN ('+','.join(['%s']*len(ids))+')' if ids else '0=1'
    date_filter=f'({alias}.{start} IS NULL OR {alias}.{start}<=%s)'
    params=[last_day_of_month(month)]
    if end:
        date_filter+=f' AND ({alias}.{end} IS NULL OR {alias}.{end}>=%s)'
        params.append(first_day_of_month(month))
    if manual is None:
        manual=f"({alias}.import_lot_id IS NULL OR {alias}.source_ligne_legacy LIKE '%%:saisie:%%')"
    scope=f'({owned} OR (({manual}) AND {alias}.{start} IS NOT NULL))'
    return f'({scope}) AND {date_filter}',tuple(ids)+tuple(params)


def _resolve_position(cur,label):
    return _resolve_position_label(cur,label)[1]


def _resolve_position_label(cur,label):
    """(libellé du référentiel, id) pour ``label`` ; jamais de création de position.

    Libellé exact d'abord, sinon variante d'écriture d'une position existante
    (« Stage interne » → « StageInterne »). Inconnu : (label, None), inchangé.
    """
    cur.execute('SELECT id,libelle FROM ref_position_admin WHERE UPPER(TRIM(libelle))=UPPER(TRIM(%s)) LIMIT 1',(label,))
    row=cur.fetchone()
    if row: return (str(row[1]) if len(row)>1 and row[1] else label),int(row[0])
    from sme_gend.services.position_codes import position_code
    code=position_code(label)
    if code is None: return label,None
    cur.execute('SELECT id,libelle FROM ref_position_admin')
    matches=[(str(lib),int(rid)) for rid,lib in cur.fetchall() if position_code(lib)==code]
    return matches[0] if len(matches)==1 else (label,None)


_RETURN_PREFIXES=('sgi:auto:activity_return:','sgi:auto:stage_end:')
_STAGE_POSITION={'LOCAL':'StageLocal','EXTERIEUR':'StageEx','INTERNE':'StageInterne'}


def _is_return_event(reference):
    return str(reference or '').startswith(_RETURN_PREFIXES)


def _event_covers(start,finish,day):
    return start is not None and start<=day and (finish is None or finish>=day)


def _return_ends_activity(event,prior):
    """Le retour ``event`` concerne-t-il l'activité ``prior`` (position en vigueur juste avant) ?"""
    from sme_gend.services.position_codes import position_code
    parts=str(event[4] or '').split(':')
    if parts[2]=='activity_return' and len(parts)>=5:
        return str(prior[4] or '')==f'sgi:auto:{parts[3]}:{parts[4]}'
    if parts[2]=='stage_end' and len(parts)>=5:
        expected=_STAGE_POSITION.get(parts[4])
        return expected is not None and position_code(prior[0])==position_code(expected)
    return True


def choose_position(events,day):
    """Position en vigueur le jour ``day`` à partir des événements datés.

    ``events`` : (libellé, début, fin, id, référence), triés par début puis id décroissants.
    L'événement commencé le plus récemment l'emporte, sauf un retour automatique (fin de
    stage, retour d'activité) : il ne s'applique que si l'agent était encore dans
    l'activité concernée la veille. Une désertion ou un changement de position survenu
    pendant le stage n'est donc plus écrasé par le « retour Présent » de fin de stage.
    """
    for event in events:
        label,start,finish=event[0],event[1],event[2]
        if not _event_covers(start,finish,day):
            continue
        if _is_return_event(event[4]):
            eve=start-timedelta(days=1)
            prior=next((e for e in events if not _is_return_event(e[4]) and _event_covers(e[1],e[2],eve)),None)
            if prior is not None and not _return_ends_activity(event,prior):
                continue
        return label
    return None


def project_positions(settings,aid,since,*,removed_kind=None,only_carriere_id=None):
    scope=POSITION_SCOPE.get()
    with MySQLConnection(settings).connect() as conn:
        with conn.cursor() as cur:
            catalog=periods(cur)
            closed_months={m for _,m,status in catalog if is_statut_ferme(status or '')}
            # Option C : un mois clôturé ne bouge plus. Seule la ligne en cours de
            # modification (scope.before) peut être écrite dans un mois clôturé.
            edited_id=str(scope.before.id) if scope and scope.before is not None else None
            eligible_periods=[pid for pid,m,_ in catalog if m and m>=since.strftime('%Y-%m')]
            changes=[]
            sql = ('SELECT c.id,p.annee_mois,c.date_fin,c.position_admin_libelle FROM carriere_situation c '
                   'JOIN sme_periode p ON p.id=c.sme_periode_id WHERE c.agent_id=%s AND (' +
                   ('p.id IN ('+','.join(['%s']*len(eligible_periods))+')' if eligible_periods else '0=1'))
            parameters = [aid, *eligible_periods]
            if scope and scope.before is not None:
                sql += ' OR c.id=%s'
                parameters.append(int(scope.before.id))
            sql += ')'
            if only_carriere_id is not None:
                sql += ' AND c.id=%s'
                parameters.append(int(only_carriere_id))
            cur.execute(sql, tuple(parameters))
            careers=cur.fetchall()
            cur.execute('SELECT position_admin,date_debut,date_fin,id,reference_decision FROM agent_position_event '
                        'WHERE agent_id=%s ORDER BY date_debut DESC,id DESC',(aid,))
            events=[(label,parse_access_date(start),parse_access_date(finish),eid,reference)
                    for label,start,finish,eid,reference in cur.fetchall()]
            for cid,raw_month,end,current in careers:
                if only_carriere_id is not None and str(cid)!=str(only_carriere_id):continue
                month=canonical_sme_mois_yyyy_mm(str(raw_month))
                if not month: continue
                ref=last_day_of_month(month)
                if parse_access_date(end): ref=min(ref,parse_access_date(end))
                chosen=choose_position(events,ref)
                if chosen is None:
                    if scope and scope.before is not None and str(cid)==str(scope.before.id):
                        chosen=scope.before.position_admin or 'Présent'
                    elif removed_kind and current==removed_kind and ref>=since:
                        chosen='Présent'
                    else: continue
                if ref<since and not(scope and scope.before is not None and str(cid)==str(scope.before.id)): continue
                # Libellé du référentiel (variante « Stage interne » → « StageInterne »).
                chosen,chosen_id=_resolve_position_label(cur,chosen)
                if chosen==current: continue
                if month in closed_months and str(cid)!=edited_id:
                    from sme_gend.services.month_freeze import note_skipped
                    note_skipped(month,'position')
                    continue
                cur.execute('UPDATE carriere_situation SET position_admin_libelle=%s,position_admin_id=%s WHERE id=%s',
                            (chosen,chosen_id,cid))
                changes.append({'carriere_id':cid,'month':month,'closed':month in closed_months,
                                'before':{'position_admin':current},'after':{'position_admin':chosen}})
    if changes:
        from sme_gend.services.temporal_projection_audit import log_temporal_projection
        log_temporal_projection(aid,'position_admin',since,changes)


def record_position(settings,aid,label,start,end=None,*,reference=None,baseline='Présent',project=True,automatic_return=True,
                    lieu=None, observation=None, replace_reference=True, autorite=None):
    start=parse_access_date(start);end=parse_access_date(end)
    if start is None: return
    if end and end<start: raise ValueError('La date de fin doit être postérieure ou égale au début.')
    with MySQLConnection(settings).connect() as conn:
        with conn.cursor() as cur:
            event_period(cur,start)
            if end:
                event_period(cur,end)
                if automatic_return:
                    event_period(cur,end+timedelta(days=1))
            if reference and replace_reference:
                cur.execute('DELETE FROM agent_position_event WHERE agent_id=%s AND reference_decision=%s',(aid,reference))
            cur.execute('INSERT INTO agent_position_event(agent_id,position_admin,date_debut,date_fin,mois_sme,reference_decision,lieu,observation,autorite) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                        (aid,label,start,end,start.strftime('%Y-%m'),reference,lieu,observation,autorite))
            if end and automatic_return:
                cur.execute('INSERT INTO agent_position_event(agent_id,position_admin,date_debut,mois_sme,reference_decision) VALUES(%s,%s,%s,%s,%s)',
                    (aid,baseline if baseline!=label else 'Présent',end+timedelta(days=1),(end+timedelta(days=1)).strftime('%Y-%m'),reference))
    scope=POSITION_SCOPE.get()
    if scope: scope.handled=True
    if project:
        project_positions(settings,aid,start)


def _return_baseline(scope):
    if scope is None:
        return 'Présent'
    before=getattr(scope,'before',None)
    return (before.position_admin if before else None) or 'Présent'


def _automatic_return_for_activity(table, actual_return):
    # An activity with no end date is still open; do not synthesize a return.
    return False


def _position_event_end(table, scheduled_end, actual_return):
    return actual_return or scheduled_end


@contextmanager
def position_edit(settings,before):
    scope=SimpleNamespace(settings=settings,before=before,handled=False)
    token=POSITION_SCOPE.set(scope)
    try:
        yield scope
        if not scope.handled and scope.before is not None:
            from sme_gend.repositories.mysql_agent_repository import MySQLAgentRepository
            after=MySQLAgentRepository(settings).fetch_by_id(scope.before.id)
            if after and after.position_admin!=scope.before.position_admin:
                plain_position_change(settings,scope.before,after,force=True)
    finally: POSITION_SCOPE.reset(token)


def plain_position_change(settings,before,after,*,force=False):
    if before.position_admin==after.position_admin or (POSITION_SCOPE.get() and not force): return
    from sme_gend.config.liste_generale_scope import resolve_liste_view_mois
    month=canonical_sme_mois_yyyy_mm(resolve_liste_view_mois(settings) or '')
    if not month: raise ValueError('Un mois SME est nécessaire pour changer la position.')
    with MySQLConnection(settings).connect() as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT agent_id FROM carriere_situation WHERE id=%s',(int(after.id),))
            aid=cur.fetchone()[0]
            start=plain_change_start(cur,aid,month)
    record_position(settings,aid,after.position_admin or 'Présent',start,baseline=before.position_admin or 'Présent')


def plain_change_start(cur,aid,month):
    """Date d'effet d'un changement de position saisi sans date pour le mois consulté.

    Par défaut le 1er du mois. Mais si une activité encore ouverte en fin de mois a
    commencé plus tard (désertion le 10, mission le 15…), un changement daté du 1er
    était aussitôt annulé par la projection (« le début le plus récent l'emporte ») :
    la fiche affichait l'ancienne position malgré « Modifications enregistrées ».
    Le changement prend donc effet au plus tôt au début de cette activité ; à date
    égale, l'événement le plus récent l'emporte. Les mois précédents ne changent pas.
    """
    first,last=first_day_of_month(month),last_day_of_month(month)
    cur.execute('SELECT MAX(date_debut) FROM agent_position_event WHERE agent_id=%s AND date_debut<=%s '
                'AND (date_fin IS NULL OR date_fin>=%s)',(aid,last,last))
    row=cur.fetchone()
    latest=parse_access_date(row[0]) if row and row[0] else None
    return max(first,latest) if latest else first


def _table_rows(cur,table,aid):
    cur.execute(f'SELECT * FROM {table} WHERE agent_id=%s ORDER BY id FOR UPDATE',(aid,))
    names=[d[0] for d in cur.description]
    records = [dict(zip(names, row)) for row in cur.fetchall()]
    return {row['id']: row for row in records}


def _event_position(table, row):
    if table == 'parcours_stage':
        return {'LOCAL': 'StageLocal', 'EXTERIEUR': 'StageEx', 'INTERNE': 'StageInterne'}[row['type_stage_code']]
    if table == 'agent_conge':
        # Tout congé, quel que soit son type, = position « CongéAdmin » (seule position
        # congé du fichier Access). Jamais « CongéExp » ni « Congé » (hors référentiel).
        return 'CongéAdmin'
    return TABLES[table][2]


def temporal_write(table,method):
    contract=signature(method)
    @wraps(method)
    def write(self,*args,**kwargs):
        from sme_gend.services.personnel_service import _personnel_write
        from sme_gend.services.sensitive_data_policy import assert_may_edit_personnel
        assert_may_edit_personnel()
        bound=contract.bind(self,*args,**kwargs).arguments
        with _personnel_write(self._settings,reason='dated_event'):
            with self._connect() as conn:
                with conn.cursor() as cur:
                    legacy=next((bound[k] for k in ('person_id','legacy_id','legacy_access_id') if k in bound),None)
                    if legacy is not None: aid=self._agent_id(cur,legacy) if hasattr(self,'_agent_id') else None
                    else:
                        event_id=next((v for k,v in bound.items() if k.endswith('_id') and k!='self'),None)
                        cur.execute(f'SELECT agent_id FROM {table} WHERE id=%s',(event_id,)); row=cur.fetchone(); aid=row[0] if row else None
                    if not aid and legacy is not None:
                        cur.execute('SELECT id FROM agent WHERE legacy_access_id=%s UNION ALL SELECT canonical_agent_id FROM agent_identity_alias WHERE alias_legacy_id=%s LIMIT 1',(legacy,legacy));row=cur.fetchone();aid=row[0] if row else None
                    if not aid: return method(self,*args,**kwargs)
                    old=_table_rows(cur,table,aid)
                    from sme_gend.services.temporal_changes import temporal_capability_enabled
                    journal_enabled=temporal_capability_enabled(self._settings)
                    override=None
                    expected=bound.get('expected')
                    token=getattr(expected,'write_token',None)
                    if token and token[0] in old:
                        original=old[token[0]]
                        if original.get('import_lot_id') is None or ':saisie:' in (original.get('source_ligne_legacy') or ''):
                            override=(self,token[1])
                    marker=PERIOD_OVERRIDE.set(override)
                    try: result=method(self,*args,**kwargs)
                    finally: PERIOD_OVERRIDE.reset(marker)
                    new=_table_rows(cur,table,aid)
                    changes=[key for key in old.keys()|new.keys() if old.get(key)!=new.get(key)]
                    start_col,end_col,kind=TABLES[table]
                    for key in changes:
                        previous=old.get(key); current=new.get(key)
                        old_start=parse_access_date(previous.get(start_col)) if previous else None
                        if old_start: event_period(cur,old_start)
                        ref=f'sgi:auto:{table}:{key}'
                        if current is None:
                            cur.execute('DELETE FROM agent_position_event WHERE agent_id=%s AND reference_decision=%s',(aid,ref))
                            if table in {'agent_mission','agent_conge','agent_desertion','parcours_stage','agent_malade'}:
                                from sme_gend.services.activity_completion import activity_return_reference
                                cur.execute('DELETE FROM agent_position_event WHERE agent_id=%s AND reference_decision=%s',
                                            (aid,activity_return_reference(table,key)))
                            if old_start: project_positions(self._settings,aid,old_start,removed_kind=_event_position(table,previous))
                            if journal_enabled:
                                from sme_gend.services.temporal_changes import record_source_change, acknowledge_projection
                                request=record_source_change(self._settings,aid,table,key,previous,None,
                                                             reason=method.__name__,enabled=True)
                                acknowledge_projection(self._settings,aid,'position',request)
                            continue
                        start=parse_access_date(current.get(start_col));end=parse_access_date(current.get(end_col)) if end_col else None
                        if not start:
                            if journal_enabled:
                                from sme_gend.services.temporal_changes import record_source_change
                                record_source_change(self._settings,aid,table,key,previous,current,
                                                     reason=method.__name__,enabled=True)
                            continue
                        actual_return=None
                        if table in {'agent_mission','agent_conge','agent_desertion','parcours_stage','agent_malade'}:
                            from sme_gend.services.activity_completion import recorded_return
                            actual_return=recorded_return(cur,aid,table,key)
                            if actual_return is not None:
                                if start>actual_return or end is not None and end!=actual_return:
                                    raise ValueError('Cette activité possède déjà un retour daté. '
                                                     'Son début doit précéder ce retour et sa date de fin validée doit être conservée.')
                                end=actual_return
                                if end_col:
                                    cur.execute(f'UPDATE {table} SET {end_col}=%s WHERE id=%s',(end,key))
                        # Une fiche importée reste rattachée à son mois d'import : seule cette
                        # période l'affiche. La déplacer vers le mois de sa date de début la
                        # faisait disparaître du mois consulté après une simple correction.
                        imported=current.get('import_lot_id') is not None and current.get('sme_periode_id') is not None
                        if imported:
                            pid=current['sme_periode_id']
                        else:
                            pid=event_period(cur,start)
                            cur.execute(f'UPDATE {table} SET sme_periode_id=%s WHERE id=%s',(pid,key))
                        if end: event_period(cur,end)
                        label=_event_position(table,current)
                        scope=POSITION_SCOPE.get()
                        baseline=_return_baseline(scope)
                        position_end=_position_event_end(table,end,actual_return)
                        record_position(self._settings,aid,label,start,position_end,reference=ref,baseline=baseline or 'Présent',
                                        automatic_return=_automatic_return_for_activity(table, actual_return))
                        if old_start and old_start<start: project_positions(self._settings,aid,old_start,removed_kind=label)
                        if journal_enabled:
                            from sme_gend.services.temporal_changes import record_source_change, acknowledge_projection
                            current['sme_periode_id']=pid
                            if end_col: current[end_col]=end
                            request=record_source_change(self._settings,aid,table,key,previous,current,
                                                         reason=method.__name__,enabled=True)
                            acknowledge_projection(self._settings,aid,'position',request)
                    return result
    return write


def install_temporal_writes(cls,mapping):
    for table,names in mapping.items():
        for name in names: setattr(cls,name,temporal_write(table,getattr(cls,name)))


def project_available_history(settings,careers, *, progress=None):
    from sme_gend.repositories.mysql_agent_dossier_repository import MySQLAgentDossierRepository
    from sme_gend.services.month_freeze import drop_frozen_careers
    careers=drop_frozen_careers(settings,careers)  # Option C : mois clôturés intacts.
    repo=MySQLAgentDossierRepository(settings)
    with MySQLConnection(settings).connect() as conn:
        with conn.cursor() as cur:
            for index, (cid,aid) in enumerate(careers, 1):
                components=set()
                for table,component in (('agent_diplome','diplome'),('agent_passation_grade','grade'),('agent_affectation','affectation')):
                    cur.execute(f'SELECT 1 FROM {table} WHERE agent_id=%s LIMIT 1',(aid,))
                    if cur.fetchone():components.add(component)
                if components:repo.sync_carriere_from_dossier(aid,str(cid),components=frozenset(components))
                project_positions(settings,aid,first_day_of_month(repo._carriere_cutoff(str(cid)).strftime('%Y-%m')),only_carriere_id=cid)
                if progress is not None:
                    progress(index, len(careers))
