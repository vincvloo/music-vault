import { NavLink } from 'react-router-dom'

export default function MemoryTabs() {
  return (
    <div className="subtabs">
      <NavLink to="/memories" end>All memories</NavLink>
      <NavLink to="/memories/people-and-places">People and places</NavLink>
      <NavLink to="/memories/on-this-day">On this day</NavLink>
      <NavLink to="/memories/letters">Monthly letter</NavLink>
      <NavLink to="/memories/capsules">Time capsules</NavLink>
    </div>
  )
}
