import { useState } from "react";

const LIMIT = 8;
const SECONDARY = /(^|\/)(tests?|__tests__|examples?|docs?)(\/|$)|\.(test|spec)\./i;

// Source files come first; test and example files stay behind "Show all".
export function EntryPointList({ files, onOpen }) {
  const [showAll, setShowAll] = useState(false);
  const main = files.filter((file) => !SECONDARY.test(file));
  const ordered = [...main, ...files.filter((file) => SECONDARY.test(file))];
  const visible = showAll ? ordered : (main.length ? main : ordered).slice(0, LIMIT);

  if (!files.length) return <p className="entry-empty">None detected</p>;

  return (
    <div className="entry-list">
      {visible.map((file) => {
        const cut = file.lastIndexOf("/") + 1;
        return (
          <button key={file} type="button" title={file} onClick={() => onOpen(file)}>
            <span className="entry-name">{file.slice(cut)}</span>
            {cut > 0 && <span className="entry-dir">{file.slice(0, cut - 1)}</span>}
          </button>
        );
      })}
      {ordered.length > visible.length || showAll ? (
        <button type="button" className="entry-more" onClick={() => setShowAll((v) => !v)}>
          {showAll ? "Show fewer" : `Show all ${ordered.length}`}
        </button>
      ) : null}
    </div>
  );
}
