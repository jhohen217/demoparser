"""Qualify first-stage AWP scope input during a continuous action return."""

WEAPON = 'weapon_awp'


def first_zoom_during_return(previous, current, before_pawn, after_pawn, *, prior_phase, return_from, zoom_event):
    """The measured scope input keeps the current fire or reload return clock."""
    return (zoom_event and prior_phase == 'return' and return_from in ('fire', 'reload')
            and previous.get('m_iItemDefinitionIndex') == current.get('m_iItemDefinitionIndex') == 9
            and previous.get('m_zoomLevel') == 0 and current.get('m_zoomLevel') == 1
            and before_pawn.get('m_bIsScoped') is False and after_pawn.get('m_bIsScoped') is True
            and previous.get('m_bInReload') is False and current.get('m_bInReload') is False)
