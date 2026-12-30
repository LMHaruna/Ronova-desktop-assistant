"""Presentation of call state, independent of capture and service operations."""


def call_presentation(state, elapsed=None, *, video=False, closing=False):
    incoming = bool(state['incoming'])
    connected = bool(state['call_requested'])
    calibrating = bool(state['active'] and '测量背景音' in state['message'])
    if closing: status = '正在退出'
    elif incoming: status = '视频来电' if video else '语音来电'
    elif state.get('voice_prepare_error'): status = '语音加载失败'
    elif state.get('voice_preparing'): status = '正在准备语音'
    elif not state.get('voice_ready',True): status = '语音未就绪'
    elif state['microphone_error']: status = '麦克风不可用'
    elif state['muted']: status = '麦克风已静音'
    elif state['playing']: status = '正在说话'
    elif state['responding']: status = '正在回应'
    elif calibrating: status = '测量背景声音'
    elif state['microphone_state']=='preparing': status = '正在准备收音'
    elif state['active']: status = '正在聆听'
    elif video and not connected: status = '正在接通'
    elif state['message'] in ('未接来电','来电已拒接','稍后提醒已设置'): status = state['message']
    else: status = '等待通话'
    timer = '等待接听' if incoming else f'{elapsed//60:02d}:{elapsed%60:02d}' if elapsed is not None else '--:--'
    if not incoming and not state.get('voice_ready',True):
        timer = '加载完成后可通话' if state.get('voice_preparing') else '点击重新加载语音'
    detail = ''
    if incoming: detail = state['incoming'].get('reason','')
    elif state.get('voice_prepare_error'): detail = state['voice_prepare_error']
    elif state['microphone_error']: detail = '检查麦克风权限与设备，然后重试。'
    elif not state.get('voice_ready',True): detail = '语音准备好后即可开始通话。'
    elif calibrating: detail = '先保持安静，约一秒后开始说话。'
    elif connected and state['speaker_muted']: detail = '扬声器已静音，回复仍会继续。'
    elif not connected: detail = '点击下方麦克风开始通话'
    return dict(status=status,timer=timer,detail=detail,
                voice='接听' if incoming else '已静音' if state['muted'] else '麦克风开' if connected else '开始通话',
                end='拒接' if incoming else '挂断',
                text='稍后提醒' if incoming else '扬声器关' if state['speaker_muted'] else '扬声器开')
