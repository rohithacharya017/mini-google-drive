document.addEventListener("DOMContentLoaded",()=>{
  const grid=document.getElementById("grid");
  const gridBtn=document.getElementById("gridBtn");
  const listBtn=document.getElementById("listBtn");
  const search=document.getElementById("search");
  const themeBtn=document.getElementById("themeToggle");

  gridBtn.addEventListener("click",()=>{
    grid.classList.add("grid-view"); grid.classList.remove("list-view");
    gridBtn.classList.add("active"); listBtn.classList.remove("active");
  });
  listBtn.addEventListener("click",()=>{
    grid.classList.add("list-view"); grid.classList.remove("grid-view");
    listBtn.classList.add("active"); gridBtn.classList.remove("active");
  });

  search.addEventListener("input",()=>{
    const q=search.value.toLowerCase();
    document.querySelectorAll(".file-card").forEach(card=>{
      const name=card.dataset.name;
      card.style.display=name.includes(q)?"block":"none";
    });
  });

  themeBtn.addEventListener("click",()=>{
    document.body.classList.toggle("dark-mode");
  });
});
