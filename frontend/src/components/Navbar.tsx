import { LogOut } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

/** Top navigation bar displaying app branding, user role badge, and sign-out button. */
export function Navbar() {
  const { profile, signOut } = useAuth();

  return (
    <header className="navbar">
      <div className="row-gap">
        <span className="navbar-brand">AI Resume Screener</span>
        {profile && (
          <span className={`badge ${profile.role === 'HR' ? 'badge-hr' : 'badge-success'}`}>
            {profile.role}
          </span>
        )}
      </div>

      {profile && (
        <div className="row-gap">
          <span className="navbar-user">
            {profile.full_name} ({profile.email})
          </span>
          <button type="button" className="btn btn-secondary" onClick={() => signOut()}>
            <LogOut size={15} />
            Sign Out
          </button>
        </div>
      )}
    </header>
  );
}
