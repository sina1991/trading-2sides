const assert = require('node:assert/strict');
const html = require('node:fs').readFileSync('TwoSides.html','utf8');
const code = html.split('<script>')[1].split('</script>')[0];
new Function(code);
const sim = new Function(code.split('const usd=')[0]+';return sim')();
for (const [ratio,cost,share,target,balance] of [[12.5,50,0,8,140],[22.5,110,0,5,132.5],[33.75,177.5,80,6,78.5]]) {
  const a=[6000,200,.8,ratio,cost,0,0,share,target];
  for(let n=0;n<5;n++){
    const z=sim(a,'L'.repeat(n)+'WL');
    assert.equal(z.rows.length,n+1);
    assert.equal(z.rows[n][2],6000+60*target);
    assert.equal(z.rows[n][3],balance);
    assert.equal(z.rows[n][0],1+Math.floor(n/2));
    if(n)assert.equal(z.rows[n-1][2],6000-120*n);
  }
  assert.equal(sim(a,'LLLLLW').net,25);
  a[2]=.4;
  assert.equal(sim(a,'LLLLLW').rows.length,5);
}
console.log('PASS');
