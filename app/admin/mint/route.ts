/* Open any card in the builder, as its editor.
 *
 * Rather than rebuild the four-step builder inside the admin page, this
 * mints an edit token and sends the operator to the builder holding it. The
 * builder already knows how to load a card from #edit=slug:token, and the
 * token rides in the fragment, which browsers never transmit - so it reaches
 * no server log on the way, exactly like an owner's own edit link. */

import { NextResponse } from 'next/server'
import { isAdmin } from '../../lib/admin'
import { mintEditToken } from '../../lib/db'

export const runtime = 'nodejs'
export const dynamic = 'force-dynamic'

export async function POST(req: Request) {
  if (!(await isAdmin())) {
    return NextResponse.redirect(new URL('/admin', req.url), { status: 303 })
  }
  const form = await req.formData()
  const slug = String(form.get('slug') ?? '').trim()
  if (!slug || !/^[a-z0-9-]+$/i.test(slug)) {
    return NextResponse.redirect(new URL('/admin?mint=bad', req.url), { status: 303 })
  }
  try {
    const token = await mintEditToken(slug)
    if (!token) return NextResponse.redirect(new URL('/admin?mint=missing', req.url), { status: 303 })
    return NextResponse.redirect(new URL(`/new#edit=${slug}:${token}`, req.url), { status: 303 })
  } catch (e) {
    console.error('[admin] mint failed', e)
    return NextResponse.redirect(new URL('/admin?mint=failed', req.url), { status: 303 })
  }
}
