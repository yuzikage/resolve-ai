import React, { useCallback, useState } from 'react'
import { clock, label, money, request, usePoll } from './api'
import { Customer } from './Customer'

const stages = ['DETECT', 'INVESTIGATE', 'DECIDE', 'ACT']
const outcomes = [['AUTO_CREDITED', 'Auto credited'], ['INFORMED', 'Informed'], ['ESCALATED', 'Escalated']]
const languages = { en: 'English', hi: 'Hindi', gu: 'Gujarati' }
const caseReasons = {
  AMBIGUOUS: 'The bank and shop gave conflicting or inconclusive answers.',
  BANK_UNAVAILABLE: 'The bank could not confirm what happened to the payment.',
}
const readOps = async () => {
  const [state, events] = await Promise.all([request('/state'), request('/events')])
  return { ...state, events }
}

function result(event) {
  const d = event.detail
  switch (event.tool) {
    case 'detect': return label(d.trigger) + ' · ' + money(d.amount_inr)
    case 'get_txn_status': return d.skipped ? 'Request skipped, circuit open' : label(d.status)
    case 'cross_check_merchant': return label(d.status) + (d.mismatch ? ' · Mismatch' : '')
    case 'check_credit_eligibility': return d.reasons.join('. ')
    case 'issue_provisional_credit': return d.error || money(d.amount_inr) + ' added to wallet'
    case 'reconcile': return d.already_reversed ? 'Already reconciled' : money(d.debit) + ' adjusted'
    case 'notify_customer': return 'Customer updated · ' + d.language?.toUpperCase()
    case 'open_case': return d.error || 'Case #' + d.case_id + ' · ' + label(d.category)
    case 'refresh_case_evidence': return d.error || 'Final bank evidence added to case #' + d.case_id
    case 'merchant_journey': return d.description
    default: return d.reason || label(event.tool)
  }
}

function EventList({ events }) {
  return <ol className="event-list">{events.map(event => <li key={event.id}>
    <time>{clock(event.created_at)}</time>
    <div><b>{event.detail.title || label(event.tool)}</b><span>{result(event)}</span></div>
  </li>)}</ol>
}

function Trace({ events }) {
  const grouped = Map.groupBy(events, event => event.txn_id)
  return <details className="panel">
    <summary>Technical trace</summary>
    {[...grouped.entries()].map(([id, rows]) => <article className="trace-item" key={id}>
      <div className="trace-title"><b>{id}</b><span>{money(rows[0].detail.amount_inr)}</span></div>
      <div className="stages">{stages.map(stage => <span key={stage}
        className={rows.some(row => row.stage === stage) ? 'seen' : ''}>{label(stage)}</span>)}</div>
      <EventList events={rows} />
    </article>)}
  </details>
}

function journeyStep(event, limits) {
  const detail = event.detail
  if (detail.error) return null
  switch (event.tool) {
    case 'detect':
      return detail.trigger === 'poll' ? ['Scheduled bank recheck', null] : null
    case 'get_txn_status':
      if (detail.skipped) return ['Bank check skipped', 'Checks are already paused for this bank.']
      if (detail.status === 'BANK_ERROR') return [
        'Bank did not answer · attempt ' + detail.consecutive_errors,
        detail.circuit_open ? 'Further checks to this bank are paused.' : 'Resolve AI will try again.',
      ]
      if (detail.status === 'PENDING') return ['Bank still checking', 'The bank has no final result yet.']
      if (detail.status === 'SUCCESS') return ['Bank reports success', 'The bank says the payment went through.']
      return detail.reason === 'DEBITED_NOT_CREDITED'
        ? ['Bank confirms failure', 'The money was debited and the recipient was not credited.']
        : ['Bank reports failure', 'The bank reports the payment as failed.']
    case 'cross_check_merchant':
      return ['Shop reports ' + detail.status.toLowerCase(), detail.mismatch ? 'This conflicts with the bank’s answer.' : null]
    case 'issue_provisional_credit':
      return [money(detail.amount_inr) + ' temporary credit added', 'App wallet balance reached ' + money(detail.balance) + '.']
    case 'reconcile':
      return detail.credited ? ['Bank reversal received', money(detail.debit) + ' adjusted from the app wallet.'] : null
    case 'open_case': {
      let reason = caseReasons[detail.category] || label(detail.category)
      if (detail.category === 'OVER_LIMIT') reason = 'Above the ' + money(limits.credit_cap_inr) + ' temporary credit cap.'
      if (detail.category === 'RATE_LIMITED') reason = 'The customer has already received ' + limits.daily_credits + ' temporary credits today.'
      return ['Case #' + detail.case_id + ' sent to a specialist', reason]
    }
    case 'refresh_case_evidence':
      return ['Case #' + detail.case_id + ' updated', 'The specialist case now includes the latest bank result.']
    case 'notify_customer':
      return ['Customer updated', 'Message sent in ' + languages[detail.language] + '.']
    default:
      return null
  }
}

function Journey({ ids, events, amounts, limits, showCase }) {
  return <section className="panel journey" aria-label="What happened">
    <div className="panel-heading"><h2>What happened</h2><span className="live">Live</span></div>
    {ids.map((id, index) => {
      const rows = events.filter(event => event.txn_id === id)
      let previousShop
      const milestones = rows.flatMap(event => {
        if (event.tool === 'cross_check_merchant') {
          const shop = event.detail.status + ':' + event.detail.mismatch
          if (shop === previousShop) return []
          previousShop = shop
        }
        const step = journeyStep(event, limits)
        return step ? [{ event, step }] : []
      })
      const caseId = rows.find(event => event.tool === 'open_case')?.detail.case_id
      return <article className="journey-payment" key={id}>
        <header><b>{money(amounts[index])} payment</b><span>{id}</span></header>
        <ol className="journey-steps">
          <li><div><b>Checkout attempt flagged</b><p>Resolve AI takes up the payment for investigation.</p></div></li>
          {milestones.map(({ event, step: [title, detail] }) => <li key={event.id}>
            <div><b>{title}</b>{detail && <p>{detail}</p>}</div>
            <time>{clock(event.created_at)}</time>
          </li>)}
        </ol>
        {caseId && <button className="case-link" onClick={() => showCase(caseId)}>View case #{caseId}</button>}
      </article>
    })}
  </section>
}

function CaseFile({ data, close }) {
  const { evidence } = data
  return <section className="case-file" aria-label="Case file">
    <div className="panel-heading"><h3>Case #{data.id} · {data.txn_id}</h3><button onClick={close}>Close</button></div>
    <b>{label(data.category)}</b>
    <p>{data.summary}</p>
    <dl>
      <div><dt>Simulated bank status</dt><dd>{label(evidence.bank_status)}</dd></div>
      <div><dt>Simulated merchant status</dt><dd>{label(evidence.merchant_status)}</dd></div>
      <div><dt>RBI framework compensation the bank owes</dt><dd>{money(data.rbi_compensation_due_inr)}</dd></div>
    </dl>
    <h4>Evidence</h4>
    <p>{evidence.reasons.join('. ')}</p>
    <p>{evidence.ledger.length ? evidence.ledger.map(entry => label(entry.kind) + ' ' + money(entry.amount_inr)).join(', ') : 'No wallet entries for this payment.'}</p>
    <details><summary>Evidence timeline</summary><EventList events={evidence.timeline} /></details>
  </section>
}

export function Ops() {
  const { data, error } = usePoll(readOps)
  const [selected, setSelected] = useState('S1')
  const [runs, setRuns] = useState({})
  const [pace, setPace] = useState('walkthrough')
  const [caseId, setCaseId] = useState(null)
  const [busy, setBusy] = useState(false)
  const [feedback, setFeedback] = useState('')
  const scenario = data?.scenarios.find(item => item.id === selected)
  const people = Object.fromEntries((data?.wallets || []).map(user => [user.id, user]))
  const person = people[scenario?.customer_id]
  const ids = runs[selected] || []
  const events = data?.events.filter(event => ids.includes(event.txn_id)) || []
  const readCase = useCallback(async () => caseId ? request('/cases/' + caseId) : null, [caseId])
  const { data: file, error: caseError } = usePoll(readCase)

  async function action(work) {
    setBusy(true)
    setFeedback('')
    try { await work() } catch (err) { setFeedback(err.message) } finally { setBusy(false) }
  }
  return <main className="ops">
    <div className="screen-heading"><h1>Resolution console</h1></div>
    {(error || feedback) && <p role="status" className="feedback">{feedback || error}</p>}
    <div className="ops-grid">
      <aside className="panel controls">
        <div className="panel-heading"><h2>Scenarios</h2></div>
        {(data?.scenarios || []).map(({ id, label, customer_id }) => <button className="scenario" disabled={busy} key={id}
          aria-pressed={id === selected} onClick={() => { setSelected(id); setCaseId(null) }}>
          <small>{id}</small><span><b>{label}</b><span>{people[customer_id]?.name}</span></span>
        </button>)}
        <label className="speed">Pace
          <select value={pace} onChange={event => setPace(event.target.value)}>
            <option value="walkthrough">Walkthrough</option>
            <option value="standard">Standard</option>
            <option value="fast">Fast</option>
          </select>
        </label>
        <button className="reset" disabled={busy || !data} onClick={() => action(async () => {
          await request('/sim/reset', {}); setCaseId(null); setRuns({})
        })}>Reset simulation</button>
      </aside>
      <div className="side">
        {scenario && <section className="panel checkout">
          <p className="checkout-meta">{person?.name} · {languages[person?.language]} · {scenario.amounts_inr.length > 1
            ? scenario.amounts_inr.length + ' payments of ' + money(scenario.amounts_inr[0])
            : money(scenario.amounts_inr[0])}</p>
          <h2>{scenario.label}</h2>
          <p>{scenario.checkout}</p>
          <p className="muted">{scenario.focus}</p>
          <button className="start-scenario" disabled={busy} onClick={() => action(async () => {
            const run = await request('/scenarios/' + selected + '/run', { pace })
            setCaseId(null)
            setRuns(previous => ({ ...previous, [selected]: run.transaction_ids }))
          })}>{ids.length ? 'Run another ' : 'Start '}{selected}</button>
        </section>}
        {!!ids.length && <Journey ids={ids} events={events} amounts={scenario.amounts_inr} limits={data.limits} showCase={setCaseId} />}
        {caseId && <section className="panel case-panel">
          {file?.id === caseId ? <CaseFile data={file} close={() => setCaseId(null)} />
            : <p role="status">{caseError ? 'Could not load case.' : 'Opening case…'}</p>}
        </section>}
        {!!events.length && <Trace events={events} />}
      </div>
      <aside className="side">
        {scenario && <Customer key={scenario.id} embeddedUser={scenario.customer_id} transactionIds={ids} />}
        <details className="panel monitoring">
          <summary>Simulation counts and bank health</summary>
          <div className="counts">{outcomes.map(([key, title]) => <div key={key}>
            <strong>{data?.counts[key] ?? 0}</strong><span>{title}</span>
          </div>)}</div>
          {data?.systemic_alert && <p className="alert" role="status">{data.systemic_alert.bank} has {data.systemic_alert.failures} recent payment failures.</p>}
          {data?.banks.map(bank => <div className="bank" key={bank.id}><span>{bank.name}</span>
            <span className={bank.circuit_open ? 'chip bad' : bank.consecutive_errors ? 'chip warn' : 'chip good'}>
              {bank.circuit_open ? 'Checks paused (circuit open)' : bank.consecutive_errors ? 'Retrying bank check' : 'Checks allowed (circuit closed)'}</span></div>)}
        </details>
        <details className="panel">
          <summary>All cases</summary>
          {data?.cases.length ? data.cases.map(item => <button className="case-link" key={item.id} disabled={busy}
            onClick={() => setCaseId(item.id)}>
            <b>#{item.id} · {label(item.category)}</b><span>{item.txn_id}</span>
          </button>) : <p className="muted">No open cases.</p>}
        </details>
      </aside>
    </div>
  </main>
}
