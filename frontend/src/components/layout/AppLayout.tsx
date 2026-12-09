import { NavLink, Outlet } from 'react-router-dom'
import { BarChart3, FileText, History, Upload } from 'lucide-react'

const navigation = [
  { to: '/', label: 'Dashboard', icon: BarChart3 },
  { to: '/submit', label: 'New evaluation', icon: Upload },
  { to: '/history', label: 'Evaluation history', icon: History },
]

export function AppLayout() {
  return (
    <div className="min-h-screen w-full bg-slate-50 text-slate-900">
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-64 border-r border-slate-200 bg-white lg:block">
        <div className="flex h-20 items-center border-b border-slate-200 px-6">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-slate-900 text-white">
            <FileText size={18} />
          </div>
          <div className="ml-3">
            <p className="text-sm font-semibold">Fraud Guard Live</p>
            <p className="text-xs text-slate-500">Invoice review</p>
          </div>
        </div>
        <nav className="space-y-1 p-4">
          {navigation.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex items-center rounded-md px-3 py-2.5 text-sm font-medium ${
                  isActive
                    ? 'bg-slate-100 text-slate-950'
                    : 'text-slate-600 hover:bg-slate-50 hover:text-slate-950'
                }`
              }
            >
              <Icon size={17} className="mr-3" />
              {label}
            </NavLink>
          ))}
        </nav>
      </aside>

      <main className="w-full lg:pl-64">
        <header className="flex h-16 items-center justify-between border-b border-slate-200 bg-white px-5 lg:px-8">
          <p className="text-sm font-semibold lg:hidden">Fraud Guard Live</p>
          <div className="ml-auto flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-emerald-500" />
            <span className="text-xs font-medium text-slate-600">Review system</span>
          </div>
        </header>
        <div className="mx-auto max-w-7xl px-5 py-8 lg:px-8">
          <Outlet />
        </div>
        <nav className="fixed inset-x-0 bottom-0 z-30 flex border-t border-slate-200 bg-white lg:hidden">
          {navigation.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex flex-1 flex-col items-center gap-1 py-2 text-[11px] ${
                  isActive ? 'text-slate-950' : 'text-slate-500'
                }`
              }
            >
              <Icon size={18} />
              {label.replace('Evaluation ', '')}
            </NavLink>
          ))}
        </nav>
      </main>
    </div>
  )
}
