export function foodSuggestions(): { name: string; unit: string }[] {
  return [
    { name: 'Äpfel', unit: 'Stück' },
    { name: 'Bananen', unit: 'Stück' },
    { name: 'Brot', unit: 'Stück' },
    { name: 'Butter', unit: 'Packung' },
    { name: 'Eier', unit: 'Stück' },
    { name: 'Gurken', unit: 'Stück' },
    { name: 'Haferflocken', unit: 'Packung' },
    { name: 'Joghurt', unit: 'Becher' },
    { name: 'Kartoffeln', unit: 'kg' },
    { name: 'Käse', unit: 'Packung' },
    { name: 'Karotten', unit: 'kg' },
    { name: 'Milch', unit: 'l' },
    { name: 'Nudeln', unit: 'Packung' },
    { name: 'Paprika', unit: 'Stück' },
    { name: 'Reis', unit: 'Packung' },
    { name: 'Salat', unit: 'Stück' },
    { name: 'Tomaten', unit: 'kg' },
    { name: 'Zwiebeln', unit: 'kg' },
    { name: 'Mehl', unit: 'Packung' },
    { name: 'Zucker', unit: 'Packung' },
    { name: 'Salz', unit: 'Packung' },
    { name: 'Öl', unit: 'l' },
    { name: 'Sahne', unit: 'Becher' },
    { name: 'Quark', unit: 'Becher' },
    { name: 'Knoblauch', unit: 'Stück' },
    { name: 'Zitronen', unit: 'Stück' },
    { name: 'Brokkoli', unit: 'Stück' },
    { name: 'Pilze', unit: 'Packung' },
    { name: 'Bohnen', unit: 'Packung' },
    { name: 'Linsen', unit: 'Packung' },
  ];
}

export function shoppingUnits(): string[] {
  return ['Stück', 'Packung', 'Becher', 'g', 'kg', 'ml', 'l'];
}
