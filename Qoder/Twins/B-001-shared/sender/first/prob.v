`timescale 1ns/1ps
`default_nettype none
// Unrolled trace of one synapse. Preceding spikes leave activity with a
// progressively smaller write gain. Every later spike reads the whole trace.
module eligibility(input wire [3:0] src,dst,input wire linear,output wire signed [8:0] value);
 function signed [8:0] term;
  input signed [8:0] h;input x;
  begin term=x ? (h+h+h) : -h;end
 endfunction
 wire signed [8:0] h1=src[0]?9'sd12:-9'sd4;
 wire signed [8:0] h2=h1+(src[1]?9'sd6:-9'sd2);
 wire signed [8:0] h3=h2+(src[2]?9'sd3:-9'sd1);
 wire signed [8:0] a=term(linear?9'sd1:h1,dst[1]);
 wire signed [8:0] b=term(linear?9'sd1:h2,dst[2]);
 wire signed [8:0] c=term(linear?9'sd1:h3,dst[3]);
 assign value=(linear?term(9'sd1,dst[0]):9'sd0)+a+b+c;
endmodule
`default_nettype wire
