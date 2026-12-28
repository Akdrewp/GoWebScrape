import { ReactNode } from "react";
import { NavLink } from "react-router-dom";

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <>
      <nav className="nav">
        <span className="nav-brand">AI Webscraper</span>
        <div className="nav-links">
          <NavLink to="/" end>
            Dashboard
          </NavLink>
          <NavLink to="/connections">Connections</NavLink>
          <NavLink to="/schemas">Schemas</NavLink>
          <NavLink to="/resources">Resources</NavLink>
          <NavLink to="/settings">LLM Providers</NavLink>
        </div>
      </nav>
      <main className="container">{children}</main>
    </>
  );
}
