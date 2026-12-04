import { useEffect, useRef, useState } from 'react'
import { CircleHelp, Lock, LockOpen, MessagesSquare, Pin, Reply, Send, SmilePlus, Trash2, CircleCheck } from 'lucide-react'
import { portalApi } from '../../lib/portalApi.js'
import { EmptyPanel, Linkified, initials, jsonBody, useCourseAction, useCourseData } from './courseUtils.jsx'

const POLL_MS = 7000
const FILTERS = [['all', 'All messages'], ['doubts', 'Doubts'], ['open', 'Open doubts'], ['pinned', 'Pinned']]

function messageTime(value) {
  const date = new Date(value)
  const today = new Date()
  const sameDay = date.toDateString() === today.toDateString()
  return new Intl.DateTimeFormat(undefined, sameDay ? { hour: 'numeric', minute: '2-digit' } : { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }).format(date)
}

function Composer({ placeholder, busy, onSend, allowDoubt, autoFocus, onCancel, compact }) {
  const [text, setText] = useState('')
  const [doubt, setDoubt] = useState(false)
  const submit = async (event) => {
    event?.preventDefault()
    if (!text.trim()) return
    const ok = await onSend(text.trim(), doubt)
    if (ok) { setText(''); setDoubt(false) }
  }
  return (
    <form className={`course-chat-composer${compact ? ' is-compact' : ''}`} onSubmit={submit}>
      <textarea
        rows={compact ? 1 : 2}
        maxLength={2000}
        value={text}
        autoFocus={autoFocus}
        placeholder={placeholder}
        aria-label={placeholder}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) submit(event) }}
      />
      <div className="course-chat-composer-actions">
        {allowDoubt && <label className="course-check"><input type="checkbox" checked={doubt} onChange={(event) => setDoubt(event.target.checked)} /> Ask as a doubt</label>}
        <small>{text.length > 1800 ? `${2000 - text.length} characters left` : 'Ctrl + Enter to send'}</small>
        {onCancel && <button type="button" className="portal-small-button" onClick={onCancel}>Cancel</button>}
        <button type="submit" className="portal-primary-button" disabled={busy || !text.trim()}><Send size={15} /> {compact ? 'Reply' : 'Send'}</button>
      </div>
    </form>
  )
}

function Message({ message, user, reactions, busy, isLead, onReact, onReply, onResolve, onPin, onDelete, pickerOpen, onTogglePicker, isReply }) {
  const fromLead = message.author.role === 'lead'
  return (
    <article className={`course-chat-message${fromLead ? ' from-lead' : ''}${message.author.id === user.id ? ' is-mine' : ''}${isReply ? ' is-reply' : ''}`}>
      <span className="course-chat-avatar" aria-hidden="true">{initials(message.author.full_name)}</span>
      <div className="course-chat-bubble">
        <header>
          <strong>{message.author.full_name}</strong>
          {fromLead && <span className="course-role-tag">Instructor</span>}
          <time dateTime={message.created_at}>{messageTime(message.created_at)}</time>
          {message.is_pinned && <span className="course-chat-flag"><Pin size={12} /> Pinned</span>}
          {message.is_doubt && <span className={`course-chat-flag ${message.is_resolved ? 'is-resolved' : 'is-open'}`}>{message.is_resolved ? <CircleCheck size={12} /> : <CircleHelp size={12} />} {message.is_resolved ? 'Resolved doubt' : 'Doubt'}</span>}
        </header>
        {message.is_deleted ? <p className="course-chat-deleted">This message was deleted.</p> : <p><Linkified text={message.body} /></p>}
        {!message.is_deleted && (
          <footer>
            {message.reactions.map((reaction) => (
              <button type="button" key={reaction.emoji} className={`course-reaction${reaction.reacted ? ' is-mine' : ''}`} disabled={busy} onClick={() => onReact(message, reaction.emoji)} aria-pressed={reaction.reacted} aria-label={`${reaction.emoji} ${reaction.count}`}>
                {reaction.emoji} <span>{reaction.count}</span>
              </button>
            ))}
            <span className="course-reaction-picker-wrap">
              <button type="button" className="course-chat-action" onClick={onTogglePicker} aria-expanded={pickerOpen} aria-label="Add reaction"><SmilePlus size={15} /></button>
              {pickerOpen && <span className="course-reaction-picker" role="menu">{reactions.map((emoji) => <button type="button" role="menuitem" key={emoji} onClick={() => onReact(message, emoji)}>{emoji}</button>)}</span>}
            </span>
            {!isReply && onReply && <button type="button" className="course-chat-action" onClick={onReply}><Reply size={14} /> Reply</button>}
            {message.can_resolve && <button type="button" className="course-chat-action" disabled={busy} onClick={() => onResolve(message)}><CircleCheck size={14} /> {message.is_resolved ? 'Reopen' : 'Mark resolved'}</button>}
            {isLead && !isReply && <button type="button" className="course-chat-action" disabled={busy} onClick={() => onPin(message)}><Pin size={14} /> {message.is_pinned ? 'Unpin' : 'Pin'}</button>}
            {message.can_delete && <button type="button" className="course-chat-action is-danger" disabled={busy} onClick={() => onDelete(message)}><Trash2 size={14} /> Delete</button>}
          </footer>
        )}
      </div>
    </article>
  )
}

export default function CourseChat({ course, isLead, user, notify, onCourseChanged }) {
  const chat = useCourseData(`/api/courses/${course.id}/chat/`)
  const [busy, run] = useCourseAction(notify)
  const [filter, setFilter] = useState('all')
  const [replyTo, setReplyTo] = useState(null)
  const [pickerFor, setPickerFor] = useState(null)
  const listRef = useRef(null)
  const lastCount = useRef(0)
  const { reload } = chat

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') reload({ quiet: true })
    }, POLL_MS)
    return () => window.clearInterval(timer)
  }, [reload])

  const messages = chat.data?.messages || []
  useEffect(() => {
    const list = listRef.current
    if (!list || messages.length === lastCount.current) return
    const nearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 160
    if (nearBottom || lastCount.current === 0) list.scrollTop = list.scrollHeight
    lastCount.current = messages.length
  }, [messages.length])

  if (chat.loading && !chat.data) return <div className="portal-loading-inline">Loading classroom chat…</div>
  if (chat.error && !chat.data) return <EmptyPanel title="Chat unavailable" detail={chat.error} />

  const locked = chat.data.locked
  const topLevel = messages.filter((message) => !message.parent)
  const replies = messages.reduce((groups, message) => {
    if (message.parent) (groups[message.parent] ||= []).push(message)
    return groups
  }, {})
  const pinned = topLevel.filter((message) => message.is_pinned && !message.is_deleted)
  const shown = topLevel.filter((message) => (
    filter === 'all'
      || (filter === 'doubts' && message.is_doubt)
      || (filter === 'open' && message.is_doubt && !message.is_resolved && !message.is_deleted)
      || (filter === 'pinned' && message.is_pinned)
  ))
  const openDoubts = topLevel.filter((message) => message.is_doubt && !message.is_resolved && !message.is_deleted).length

  const apply = async (action, success) => {
    const result = await run(action, success)
    if (result.ok && result.result?.messages) chat.setData(result.result)
    return result.ok
  }
  const send = (body, isDoubt, parent = null) => apply(() => portalApi(`/api/courses/${course.id}/chat/`, { method: 'POST', ...jsonBody({ body, is_doubt: isDoubt, parent }) }))
  const react = (message, emoji) => { setPickerFor(null); apply(() => portalApi(`/api/course-chat/${message.id}/reactions/`, { method: 'POST', ...jsonBody({ emoji }) })) }
  const resolve = (message) => apply(() => portalApi(`/api/course-chat/${message.id}/`, { method: 'PATCH', ...jsonBody({ is_resolved: !message.is_resolved }) }), message.is_resolved ? 'Doubt reopened.' : 'Doubt marked as resolved.')
  const pin = (message) => apply(() => portalApi(`/api/course-chat/${message.id}/`, { method: 'PATCH', ...jsonBody({ is_pinned: !message.is_pinned }) }), message.is_pinned ? 'Message unpinned.' : 'Message pinned for the class.')
  const remove = (message) => { if (window.confirm('Delete this message for everyone?')) apply(() => portalApi(`/api/course-chat/${message.id}/`, { method: 'DELETE' }), 'Message deleted.') }
  const toggleLock = async () => {
    const result = await run(() => portalApi(`/api/courses/${course.id}/`, { method: 'PATCH', ...jsonBody({ chat_locked: !locked }) }), locked ? 'Classroom chat reopened for students.' : 'Classroom chat paused. Students can read but not post.')
    if (result.ok) { onCourseChanged?.(result.result); reload({ quiet: true }) }
  }

  const messageProps = {
    user, isLead, busy, reactions: chat.data.reactions,
    onReact: react, onResolve: resolve, onPin: pin, onDelete: remove,
  }

  return (
    <section className="course-chat">
      <header className="course-chat-header">
        <div>
          <span className="portal-kicker">{isLead ? 'MANAGE GROUP CHAT' : 'CLASSROOM CHAT'}</span>
          <h3>{course.title}</h3>
          <p>{topLevel.length} conversation{topLevel.length === 1 ? '' : 's'} · {openDoubts} open doubt{openDoubts === 1 ? '' : 's'}{locked ? ' · Paused by the instructor' : ''}</p>
        </div>
        {isLead && <button type="button" className="portal-secondary-button" disabled={busy} onClick={toggleLock}>{locked ? <><LockOpen size={15} /> Reopen chat</> : <><Lock size={15} /> Pause chat</>}</button>}
      </header>
      <div className="course-chat-filters" role="tablist" aria-label="Filter messages">
        {FILTERS.map(([key, label]) => <button type="button" role="tab" aria-selected={filter === key} key={key} className={filter === key ? 'active' : ''} onClick={() => setFilter(key)}>{label}</button>)}
      </div>
      {pinned.length > 0 && filter !== 'pinned' && (
        <div className="course-chat-pinned">
          {pinned.map((message) => <button type="button" key={message.id} onClick={() => setFilter('pinned')}><Pin size={13} /> <strong>{message.author.full_name}:</strong> {message.body.slice(0, 140)}</button>)}
        </div>
      )}
      <div className="course-chat-list" ref={listRef} aria-live="polite">
        {shown.length === 0 ? (
          <EmptyPanel icon={MessagesSquare} title={filter === 'all' ? 'Start the conversation' : 'Nothing here yet'} detail={filter === 'all' ? 'Ask a doubt or share something useful with your class.' : 'Messages matching this filter will appear here.'} />
        ) : shown.map((message) => (
          <div className="course-chat-thread" key={message.id}>
            <Message
              {...messageProps}
              message={message}
              pickerOpen={pickerFor === message.id}
              onTogglePicker={() => setPickerFor(pickerFor === message.id ? null : message.id)}
              onReply={!locked || isLead ? () => setReplyTo(replyTo === message.id ? null : message.id) : null}
            />
            {(replies[message.id] || []).map((reply) => (
              <Message
                {...messageProps}
                key={reply.id}
                message={reply}
                isReply
                pickerOpen={pickerFor === reply.id}
                onTogglePicker={() => setPickerFor(pickerFor === reply.id ? null : reply.id)}
              />
            ))}
            {replyTo === message.id && (
              <Composer compact autoFocus busy={busy} placeholder={`Reply to ${message.author.full_name}`} onCancel={() => setReplyTo(null)} onSend={async (body) => {
                const ok = await send(body, false, message.id)
                if (ok) setReplyTo(null)
                return ok
              }} />
            )}
          </div>
        ))}
      </div>
      {locked && !isLead
        ? <p className="course-chat-locked"><Lock size={15} /> The instructor has paused this chat. You can still read every message.</p>
        : <Composer busy={busy} allowDoubt={!isLead} placeholder={isLead ? 'Message your class…' : 'Ask a doubt or message your class…'} onSend={(body, isDoubt) => send(body, isDoubt)} />}
    </section>
  )
}
