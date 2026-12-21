`timescale 1ns/1ps
`default_nettype none
// Homogeneous signed delayed response. Neither time index nor identity is an input.
module cellstep(input wire signed [5:0] previous,input wire signed [9:0] lateral,
 input wire stimulus,disable_feedback,forget,output reg signed [5:0] activity);
 integer v;
 always @* begin
  v={{26{previous[5]}},previous};
  if(v<0)v=((-v)*3)>>2;else v=-((v*3)>>2);
  if(forget)v=0;
  if(!disable_feedback&&!forget)begin
   if(lateral>0)v=v+1;else if(lateral<0)v=v-1;
  end
  if(stimulus)v=v+12;
  if(v>31)activity=31;else if(v< -31)activity= -31;else activity=v[5:0];
 end
endmodule
`default_nettype wire
