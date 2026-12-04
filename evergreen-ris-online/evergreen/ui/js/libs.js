// Loads React, Recharts and htm. First from /vendor (copied by the installer, works with no internet), else from the CDN.
(function(){
  var L=[["react.production.min.js","https://cdn.jsdelivr.net/npm/react@18.3.1/umd/react.production.min.js"],
         ["react-dom.production.min.js","https://cdn.jsdelivr.net/npm/react-dom@18.3.1/umd/react-dom.production.min.js"],
         ["prop-types.min.js","https://cdn.jsdelivr.net/npm/prop-types@15.8.1/prop-types.min.js"],
         ["react-is.production.min.js","https://cdn.jsdelivr.net/npm/react-is@18.3.1/umd/react-is.production.min.js"],
         ["Recharts.js","https://cdn.jsdelivr.net/npm/recharts@2.12.7/umd/Recharts.js"],
         ["htm.umd.js","https://cdn.jsdelivr.net/npm/htm@3.1.1/dist/htm.umd.js"]];
  L.forEach(function(x){
    var r=new XMLHttpRequest();r.open("GET","/vendor/"+x[0],false);
    try{r.send()}catch(e){}
    var src=(r.status===200&&r.responseText.length>500)?"/vendor/"+x[0]:x[1];
    document.write('<script src="'+src+'"><\/script>');
  });
})();
