import type { Metadata, Viewport } from 'next'
import { Plus_Jakarta_Sans } from 'next/font/google'
import { Providers } from '@/components/Providers'
import './globals.css'

const jakarta = Plus_Jakarta_Sans({
  subsets: ['latin'],
  weight: ['400', '500', '600', '700', '800'],
  variable: '--font-jakarta',
  display: 'swap',
})

export const metadata: Metadata = {
  title: 'DP-Hogar Panel Clínico',
  description: 'Panel clínico de DP-Hogar para el seguimiento domiciliario de pacientes en diálisis peritoneal.',
  icons: { icon: '/icon.svg', apple: '/apple-icon.png' },
}

export const viewport: Viewport = {
  colorScheme: 'light',
  themeColor: '#F3F8F7',
  viewportFit: 'cover',
}

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="es-DO" className={jakarta.variable}>
      <body>
        <div className="backdrop" aria-hidden="true"><i className="a" /><i className="b" /><i className="c" /><i className="floor" /></div>
        <Providers>{children}</Providers>
      </body>
    </html>
  )
}
