/* GET /api/admin/cards
 *
 * A read-only JSON list of cards and the websites their owners published,
 * for the weekly audit job to poll.
 *
 * The admin page is behind a cookie that only a browser can hold, so nothing
 * scheduled can read the list. This gives a machine a way in without handing
 * it the admin password.
 *
 * Auth is a bearer token in the Authorization header, NOT a query parameter:
 * query strings end up in access logs, CDN logs and Referer headers, and a
 * long-lived shared secret should not be sitting in any of them.
 *
 * Each individual card is already public - that is the whole point of a
 * business card. The list of who signed up is not, which is why this is
 * behind a key at all.
 */

import { db } from '../../../lib/db'
import type { Card, CardLink } from '../../../lib/card'

export const runtime = 'nodejs'
export const dynamic = 'force-dynamic'

function tokenMatches(given: string, expected: string): boolean {
  if (!expected || !given) return false
  const a = Buffer.from(given), b = Buffer.from(expected)
  if (a.length !== b.length) return false
  let diff = 0
  for (let i = 0; i < a.length; i++) diff |= a[i] ^ b[i]
  return diff === 0
}

const pick = (links: CardLink[] | undefined, kind: CardLink['kind']) =>
  links?.find(l => l.kind === kind)?.value?.trim() || null

export async function GET(req: Request) {
  const expected = process.env.CARDS_ADMIN_KEY
  if (!expected) {
    return Response.json({ ok: false, error: 'not_configured' }, { status: 503 })
  }

  const auth = req.headers.get('authorization') || ''
  const given = auth.toLowerCase().startsWith('bearer ') ? auth.slice(7).trim() : ''
  if (!tokenMatches(given, expected)) {
    return Response.json({ ok: false, error: 'unauthorized' }, { status: 401 })
  }

  const sql = db()
  if (!sql) {
    return Response.json({ ok: false, error: 'no_database' }, { status: 503 })
  }

  const rows = (await sql`
    select slug, data, created_at
      from cards
     order by created_at desc
     limit 500`) as Array<Record<string, unknown>>

  const cards = rows.map(r => {
    const card = (r.data || {}) as Card
    return {
      slug: String(r.slug),
      name: (card.name || '').trim() || null,
      org: card.org?.trim() || null,
      title: card.title?.trim() || null,
      location: card.location?.trim() || null,
      website: pick(card.links, 'website'),
      email: pick(card.links, 'email'),
      created_at: String(r.created_at),
    }
  })

  return Response.json(
    { ok: true, count: cards.length, cards },
    { headers: { 'Cache-Control': 'no-store' } },
  )
}
